#!/usr/bin/env python3
"""
MachPay Agent Simulator for E2E Testing.

This script simulates an AI agent making paid API requests through
a MachPay Gateway. It's designed for E2E testing against the local
Docker Compose stack.

Usage:
    # Start the E2E stack first
    $ cd machpay-backend && docker compose -f docker-compose.e2e.yml up -d

    # Run the simulator
    $ python tests/e2e/sim_agent.py

    # With custom settings
    $ TARGET_URL=http://localhost:8082 NUM_REQUESTS=20 python tests/e2e/sim_agent.py

Environment Variables:
    TARGET_URL      - Gateway URL to call (default: http://localhost:8082)
    RECEIVER_URL    - Telemetry receiver URL (default: http://localhost:8080)
    API_URL         - MachPay API URL (default: http://localhost:8081)
    DB_DSN          - Database connection string for seeding
    NUM_REQUESTS    - Number of requests to make (default: 10)
    REQUEST_DELAY   - Delay between requests in seconds (default: 1.0)
    AGENT_SECRET    - Existing agent secret (optional, generates new if not set)
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import random
import struct
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import httpx
from rich.console import Console
from rich.live import Live
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn
from rich.table import Table
from solders.keypair import Keypair

# Add src to path for local development
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

from machpay.auth.signer import PaymentSigner

# =============================================================================
# Configuration
# =============================================================================

@dataclass
class SimConfig:
    """Simulation configuration from environment."""
    target_url: str = field(default_factory=lambda: os.getenv("TARGET_URL", "http://localhost:8082"))
    receiver_url: str = field(default_factory=lambda: os.getenv("RECEIVER_URL", "http://localhost:8080"))
    api_url: str = field(default_factory=lambda: os.getenv("API_URL", "http://localhost:8081"))
    db_dsn: str = field(default_factory=lambda: os.getenv(
        "DB_DSN", 
        "postgres://machpay_e2e:machpay_e2e_secret@localhost:5433/machpay_e2e_db"
    ))
    num_requests: int = field(default_factory=lambda: int(os.getenv("NUM_REQUESTS", "10")))
    request_delay: float = field(default_factory=lambda: float(os.getenv("REQUEST_DELAY", "1.0")))
    agent_secret: str | None = field(default_factory=lambda: os.getenv("AGENT_SECRET"))
    seed_balance: bool = field(default_factory=lambda: os.getenv("SEED_BALANCE", "true").lower() == "true")
    
    # Payment settings
    payment_amount: int = 1000  # 0.001 USDC (in micro-units)
    payment_ttl: int = 300  # 5 minutes


# =============================================================================
# Metrics Collection
# =============================================================================

@dataclass
class SimMetrics:
    """Metrics collected during simulation."""
    start_time: float = field(default_factory=time.time)
    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    payment_402_count: int = 0
    total_latency_ms: float = 0.0
    min_latency_ms: float = float("inf")
    max_latency_ms: float = 0.0
    total_spent_atomic: int = 0
    errors: list[str] = field(default_factory=list)
    
    @property
    def avg_latency_ms(self) -> float:
        if self.total_requests == 0:
            return 0.0
        return self.total_latency_ms / self.total_requests
    
    @property
    def success_rate(self) -> float:
        if self.total_requests == 0:
            return 0.0
        return (self.successful_requests / self.total_requests) * 100
    
    @property
    def elapsed_seconds(self) -> float:
        return time.time() - self.start_time
    
    @property
    def requests_per_second(self) -> float:
        if self.elapsed_seconds == 0:
            return 0.0
        return self.total_requests / self.elapsed_seconds

    def record_request(self, success: bool, latency_ms: float, amount: int = 0, error: str | None = None):
        self.total_requests += 1
        self.total_latency_ms += latency_ms
        self.min_latency_ms = min(self.min_latency_ms, latency_ms)
        self.max_latency_ms = max(self.max_latency_ms, latency_ms)
        
        if success:
            self.successful_requests += 1
            self.total_spent_atomic += amount
        else:
            self.failed_requests += 1
            if error:
                self.errors.append(error)


# =============================================================================
# Telemetry Packet Builder
# =============================================================================

@dataclass
class InteractionStats:
    """Stats for a single vendor interaction."""
    vendor_id: str
    attempts: int = 0
    successes: int = 0
    failures: int = 0
    total_latency_ms: float = 0.0
    total_spend_atomic: int = 0


class TelemetryBuffer:
    """Collects metrics for periodic telemetry emission."""
    
    def __init__(self, agent_id: str, sdk_version: str = "0.1.0-e2e"):
        self.agent_id = agent_id
        self.sdk_version = sdk_version
        self.period_start = int(time.time())
        self.interactions: dict[str, InteractionStats] = {}
        self.sol_balance: int = 0
        self.usdc_balance: int = 0
        
    def record(self, vendor_id: str, success: bool, latency_ms: float, amount: int = 0):
        if vendor_id not in self.interactions:
            self.interactions[vendor_id] = InteractionStats(vendor_id=vendor_id)
        
        stats = self.interactions[vendor_id]
        stats.attempts += 1
        stats.total_latency_ms += latency_ms
        
        if success:
            stats.successes += 1
            stats.total_spend_atomic += amount
        else:
            stats.failures += 1
    
    def set_balances(self, sol_lamports: int, usdc_atomic: int):
        self.sol_balance = sol_lamports
        self.usdc_balance = usdc_atomic
    
    def build_packet(self) -> dict[str, Any]:
        """Build telemetry packet matching AgentTelemetryPacket format."""
        now = int(time.time())
        period_seconds = now - self.period_start
        
        # Build interactions map
        interactions = {}
        total_requests = 0
        total_payments = 0
        total_spend = 0
        
        for vendor_id, stats in self.interactions.items():
            interactions[vendor_id] = {
                "attempts": stats.attempts,
                "successes": stats.successes,
                "failures": stats.failures,
                "avg_latency_ms": stats.total_latency_ms / stats.attempts if stats.attempts > 0 else 0,
                "total_spend_atomic": stats.total_spend_atomic,
            }
            total_requests += stats.attempts
            total_payments += stats.successes
            total_spend += stats.total_spend_atomic
        
        return {
            "data": {
                "agent_id": self.agent_id,
                "sdk_version": self.sdk_version,
                "period_start": self.period_start,
                "period_end": now,
                "wallet": {
                    "sol_balance_lamports": self.sol_balance,
                    "usdc_balance_atomic": self.usdc_balance,
                    "low_balance_warnings": 1 if self.usdc_balance < 5_000_000 else 0,
                },
                "interactions": interactions,
            }
        }
    
    def reset(self):
        """Reset buffer for next period."""
        self.period_start = int(time.time())
        self.interactions.clear()


# =============================================================================
# Database Seeding
# =============================================================================

async def seed_agent_balance(dsn: str, agent_pubkey: str, usdc_amount: float = 1000.0):
    """
    Seed the E2E database with agent balance.
    
    This creates/updates entries in the `balances` table so the agent
    can make payments through the gateway.
    """
    try:
        import asyncpg
    except ImportError:
        print("⚠️  asyncpg not installed, skipping database seeding")
        print("   Install with: pip install asyncpg")
        return False
    
    try:
        conn = await asyncpg.connect(dsn)
        
        # First, ensure a user exists for this agent (mock user)
        user_id = await conn.fetchval("""
            INSERT INTO users (email, display_name, role, is_onboarded, wallet_address, created_at, updated_at)
            VALUES ($1, 'E2E Sim Agent', 'agent', TRUE, $2, NOW(), NOW())
            ON CONFLICT (email) DO UPDATE SET wallet_address = EXCLUDED.wallet_address
            RETURNING id
        """, f"sim-agent-{agent_pubkey[:8]}@e2e.machpay.xyz", agent_pubkey.lower())
        
        # Seed balance
        await conn.execute("""
            INSERT INTO balances (user_id, available_amount, pending_liabilities, reserved_amount, created_at, updated_at)
            VALUES ($1, $2, 0, 0, NOW(), NOW())
            ON CONFLICT (user_id) DO UPDATE SET 
                available_amount = EXCLUDED.available_amount,
                updated_at = NOW()
        """, user_id, usdc_amount)
        
        await conn.close()
        return True
    except Exception as e:
        print(f"⚠️  Database seeding failed: {e}")
        return False


# =============================================================================
# Payment Request Builder
# =============================================================================

def build_payment_header(
    keypair: Keypair,
    gateway_id: str,
    amount: int,
    nonce: int,
    deadline: int,
) -> str:
    """
    Build the X-MachPay-Auth header for payment.
    
    Format: base64(agent_id | gateway_id | amount | nonce | deadline | signature)
    """
    signer = PaymentSigner()
    
    # Sign the payment intent
    from solders.pubkey import Pubkey
    gateway_pubkey = Pubkey.from_string(gateway_id)
    
    signature = signer.sign_intent(
        keypair=keypair,
        gateway_id=gateway_pubkey,
        amount=amount,
        nonce=nonce,
        deadline=deadline,
    )
    
    # Build payload
    agent_id = str(keypair.pubkey())
    payload = {
        "agent_id": agent_id,
        "gateway_id": gateway_id,
        "amount": amount,
        "nonce": nonce,
        "deadline": deadline,
        "signature": base64.b64encode(signature).decode(),
    }
    
    return base64.b64encode(json.dumps(payload).encode()).decode()


# =============================================================================
# Agent Simulator
# =============================================================================

class AgentSimulator:
    """
    Simulates an AI agent making paid API requests.
    """
    
    def __init__(self, config: SimConfig, console: Console):
        self.config = config
        self.console = console
        self.metrics = SimMetrics()
        
        # Generate or load keypair
        if config.agent_secret:
            from machpay.auth.keypair import load_keypair
            self.keypair = load_keypair(config.agent_secret)
            self.console.print(f"[dim]Loaded existing keypair[/dim]")
        else:
            self.keypair = Keypair()
            self.console.print(f"[dim]Generated new keypair[/dim]")
        
        self.agent_id = str(self.keypair.pubkey())
        self.nonce = int(time.time() * 1000)  # Start nonce from current time
        
        # Telemetry buffer
        self.telemetry = TelemetryBuffer(self.agent_id)
        
        # HTTP client
        self.http: httpx.AsyncClient | None = None
        
        # Gateway ID (vendor pubkey) - REQUIRED for payment signing
        self.gateway_id = os.getenv("GATEWAY_ID")
        if not self.gateway_id:
            raise ValueError(
                "GATEWAY_ID environment variable is required. "
                "Set it to the vendor's Solana public key (Base58). "
                "This must match the pubkey derived from the gateway's MACHPAY_VENDOR_PRIVATE_KEY."
            )
        self.console.print(f"[dim]Using Gateway ID: {self.gateway_id[:8]}...{self.gateway_id[-8:]}[/dim]")
    
    async def setup(self):
        """Initialize connections and seed data."""
        self.http = httpx.AsyncClient(timeout=30.0)
        
        # Seed database with agent balance
        if self.config.seed_balance:
            self.console.print("[dim]Seeding database with agent balance...[/dim]")
            success = await seed_agent_balance(
                self.config.db_dsn,
                self.agent_id,
                usdc_amount=1000.0,  # $1000 USDC
            )
            if success:
                self.console.print("[green]✓[/green] Database seeded")
            else:
                self.console.print("[yellow]⚠️  Database seeding skipped[/yellow]")
    
    async def teardown(self):
        """Cleanup and flush telemetry."""
        # Flush final telemetry
        await self.emit_telemetry()
        
        if self.http:
            await self.http.aclose()
    
    async def make_request(self, endpoint: str = "/api/test") -> tuple[bool, float, str | None]:
        """
        Make a single paid request to the gateway.
        
        Returns:
            Tuple of (success, latency_ms, error_message)
        """
        url = f"{self.config.target_url}{endpoint}"
        self.nonce += 1
        deadline = int(time.time()) + self.config.payment_ttl
        
        # Build payment header
        try:
            auth_header = build_payment_header(
                self.keypair,
                self.gateway_id,
                self.config.payment_amount,
                self.nonce,
                deadline,
            )
        except Exception as e:
            return False, 0.0, f"Failed to build payment header: {e}"
        
        headers = {
            "X-MachPay-Auth": auth_header,
            "X-MachPay-Agent": self.agent_id,
            "Content-Type": "application/json",
        }
        
        # Make request
        start = time.perf_counter()
        try:
            response = await self.http.post(
                url,
                headers=headers,
                json={"test": True, "timestamp": datetime.now().isoformat()},
            )
            latency_ms = (time.perf_counter() - start) * 1000
            
            if response.status_code == 200:
                return True, latency_ms, None
            elif response.status_code == 402:
                self.metrics.payment_402_count += 1
                return False, latency_ms, f"Payment Required: {response.text}"
            else:
                return False, latency_ms, f"HTTP {response.status_code}: {response.text[:100]}"
                
        except httpx.TimeoutException:
            latency_ms = (time.perf_counter() - start) * 1000
            return False, latency_ms, "Request timeout"
        except httpx.ConnectError as e:
            return False, 0.0, f"Connection error: {e}"
        except Exception as e:
            latency_ms = (time.perf_counter() - start) * 1000
            return False, latency_ms, f"Unexpected error: {e}"
    
    async def emit_telemetry(self):
        """Send telemetry packet to receiver."""
        if not self.http:
            return
        
        packet = self.telemetry.build_packet()
        
        try:
            response = await self.http.post(
                f"{self.config.receiver_url}/v1/agent",
                json=packet,
                headers={"Content-Type": "application/json"},
            )
            if response.status_code == 200:
                self.console.print("[dim]📡 Telemetry sent[/dim]")
            else:
                self.console.print(f"[yellow]⚠️  Telemetry failed: {response.status_code}[/yellow]")
        except Exception as e:
            self.console.print(f"[yellow]⚠️  Telemetry error: {e}[/yellow]")
        
        self.telemetry.reset()
    
    async def run(self):
        """Run the simulation."""
        await self.setup()
        
        self.console.print()
        self.console.print(Panel.fit(
            f"[bold]Agent:[/bold] {self.agent_id}\n"
            f"[bold]Target:[/bold] {self.config.target_url}\n"
            f"[bold]Requests:[/bold] {self.config.num_requests}\n"
            f"[bold]Delay:[/bold] {self.config.request_delay}s",
            title="🤖 Agent Simulator",
            border_style="blue",
        ))
        self.console.print()
        
        # Run request loop with progress
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
            console=self.console,
        ) as progress:
            task = progress.add_task(
                "[cyan]Making requests...",
                total=self.config.num_requests,
            )
            
            for i in range(self.config.num_requests):
                success, latency_ms, error = await self.make_request()
                
                # Record metrics
                amount = self.config.payment_amount if success else 0
                self.metrics.record_request(success, latency_ms, amount, error)
                
                # Record for telemetry
                self.telemetry.record(
                    vendor_id=self.gateway_id,
                    success=success,
                    latency_ms=latency_ms,
                    amount=amount,
                )
                
                # Update progress
                status = "✓" if success else "✗"
                progress.update(
                    task,
                    advance=1,
                    description=f"[cyan]Request {i+1}/{self.config.num_requests} [{status}] {latency_ms:.0f}ms",
                )
                
                # Emit telemetry periodically (every 5 requests)
                if (i + 1) % 5 == 0:
                    await self.emit_telemetry()
                
                # Delay between requests
                if i < self.config.num_requests - 1:
                    await asyncio.sleep(self.config.request_delay)
        
        # Final telemetry flush
        await self.teardown()
        
        # Display results
        self._display_results()
    
    def _display_results(self):
        """Display simulation results."""
        m = self.metrics
        
        # Results table
        table = Table(show_header=False, box=None, padding=(0, 2))
        table.add_column("Metric", style="bold")
        table.add_column("Value", justify="right")
        
        table.add_row("Total Requests", str(m.total_requests))
        table.add_row("Successful", f"[green]{m.successful_requests}[/green]")
        table.add_row("Failed", f"[red]{m.failed_requests}[/red]" if m.failed_requests > 0 else "0")
        table.add_row("402 Responses", str(m.payment_402_count))
        table.add_row("", "")
        table.add_row("Success Rate", f"{m.success_rate:.1f}%")
        table.add_row("Avg Latency", f"{m.avg_latency_ms:.1f}ms")
        table.add_row("Min Latency", f"{m.min_latency_ms:.1f}ms" if m.min_latency_ms != float("inf") else "N/A")
        table.add_row("Max Latency", f"{m.max_latency_ms:.1f}ms")
        table.add_row("", "")
        table.add_row("Total Spent", f"${m.total_spent_atomic / 1_000_000:.4f} USDC")
        table.add_row("Duration", f"{m.elapsed_seconds:.1f}s")
        table.add_row("Throughput", f"{m.requests_per_second:.2f} req/s")
        
        self.console.print()
        self.console.print(Panel(
            table,
            title="📊 Simulation Results",
            border_style="green" if m.success_rate >= 95 else "yellow",
        ))
        
        # Show errors if any
        if m.errors:
            self.console.print()
            self.console.print("[bold red]Errors:[/bold red]")
            for err in m.errors[:5]:  # Show first 5 errors
                self.console.print(f"  • {err[:80]}")
            if len(m.errors) > 5:
                self.console.print(f"  ... and {len(m.errors) - 5} more")


# =============================================================================
# Main Entry Point
# =============================================================================

async def main():
    console = Console()
    
    console.print()
    console.print("[bold blue]MachPay Agent Simulator[/bold blue]")
    console.print("=" * 40)
    
    config = SimConfig()
    
    # Check if target is reachable
    console.print(f"[dim]Checking target: {config.target_url}...[/dim]")
    try:
        async with httpx.AsyncClient(timeout=5.0) as http:
            response = await http.get(f"{config.target_url}/health")
            if response.status_code != 200:
                console.print(f"[yellow]⚠️  Target health check returned {response.status_code}[/yellow]")
    except Exception as e:
        console.print(f"[red]✗ Cannot reach target: {e}[/red]")
        console.print("[dim]Make sure the E2E stack is running:[/dim]")
        console.print("[dim]  docker compose -f docker-compose.e2e.yml up -d[/dim]")
        sys.exit(1)
    
    console.print("[green]✓[/green] Target reachable")
    
    # Run simulation
    simulator = AgentSimulator(config, console)
    await simulator.run()
    
    console.print()
    console.print("[bold green]Simulation complete![/bold green]")


if __name__ == "__main__":
    asyncio.run(main())

