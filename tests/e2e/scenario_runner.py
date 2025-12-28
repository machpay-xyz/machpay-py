#!/usr/bin/env python3
"""
MachPay E2E Scenario Runner.

This script runs inside the agent-simulator container to execute
end-to-end test scenarios against the MachPay payment network.

Scenarios Tested:
    1. Pay for premium weather data through the gateway
    2. Verify the response contains expected data
    3. Flush telemetry to the receiver

Usage:
    python scenario_runner.py

Environment Variables:
    TARGET_URL          - Gateway URL to call (e.g., http://gateway:8080/weather)
    AGENT_SECRET_PATH   - Path to keypair JSON file (optional)
    MACHPAY_AGENT_SECRET - Base58 keypair (alternative to file)
    RECEIVER_URL        - Telemetry receiver URL
    API_URL             - MachPay API URL

Exit Codes:
    0 - All scenarios passed
    1 - Scenario failed (assertion error)
    2 - Configuration error
    3 - Network/connection error
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# =============================================================================
# Configuration
# =============================================================================

class Config:
    """E2E test configuration from environment."""
    
    def __init__(self) -> None:
        # Required
        self.target_url = os.getenv("TARGET_URL", "http://gateway:8080/weather")
        
        # Agent identity - either from file or direct secret
        self.agent_secret_path = os.getenv("AGENT_SECRET_PATH", "")
        self.agent_secret = os.getenv("MACHPAY_AGENT_SECRET", "")
        
        # MachPay services
        self.receiver_url = os.getenv("RECEIVER_URL", "http://receiver:8080")
        self.api_url = os.getenv("API_URL", "http://api:8081")
        self.rpc_url = os.getenv("MACHPAY_RPC_URL", "https://api.devnet.solana.com")
        
        # Test settings
        self.verbose = os.getenv("VERBOSE", "true").lower() == "true"
        self.timeout = float(os.getenv("REQUEST_TIMEOUT", "30"))
        
        # Continuous mode settings
        self.continuous = os.getenv("CONTINUOUS", "false").lower() == "true"
        self.interval = float(os.getenv("INTERVAL_SECONDS", "10"))
    
    def load_agent_secret(self) -> str:
        """Load agent secret from file or environment.
        
        Returns the secret in a format that load_keypair() can handle:
        - Base58 encoded private key
        - JSON array of bytes (e.g., [1, 2, 3, ...])
        """
        # Priority 1: Direct secret from env
        if self.agent_secret:
            return self.agent_secret
        
        # Priority 2: Load from file path
        if self.agent_secret_path:
            path = Path(self.agent_secret_path)
            if path.exists():
                content = path.read_text().strip()
                # The content can be either:
                # 1. JSON array: [1, 2, 3, ...] - pass through as-is (load_keypair handles it)
                # 2. Base58 string - pass through as-is
                # 3. JSON object with "secret" key
                try:
                    data = json.loads(content)
                    if isinstance(data, list):
                        # Return the JSON string as-is, load_keypair handles JSON arrays
                        return content
                    elif isinstance(data, dict) and "secret" in data:
                        return data["secret"]
                    else:
                        # Unknown JSON format, try as-is
                        return content
                except json.JSONDecodeError:
                    # Not JSON, assume it's Base58
                    return content
            else:
                raise FileNotFoundError(f"Keypair file not found: {path}")
        
        raise ValueError(
            "No agent secret configured. Set MACHPAY_AGENT_SECRET or AGENT_SECRET_PATH"
        )
    
    def validate(self) -> None:
        """Validate configuration."""
        if not self.target_url:
            raise ValueError("TARGET_URL is required")


# =============================================================================
# Logging
# =============================================================================

class Colors:
    """ANSI color codes for terminal output."""
    RESET = "\033[0m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    RED = "\033[91m"
    CYAN = "\033[96m"
    BOLD = "\033[1m"
    DIM = "\033[2m"


def log(level: str, message: str, **kwargs: Any) -> None:
    """Print structured log message."""
    timestamp = datetime.now(timezone.utc).strftime("%H:%M:%S.%f")[:-3]
    
    colors = {
        "INFO": Colors.GREEN,
        "WARN": Colors.YELLOW,
        "ERROR": Colors.RED,
        "DEBUG": Colors.DIM,
        "STEP": Colors.CYAN,
        "PASS": Colors.GREEN + Colors.BOLD,
        "FAIL": Colors.RED + Colors.BOLD,
    }
    color = colors.get(level, Colors.RESET)
    
    extra = " ".join(f"{k}={v}" for k, v in kwargs.items())
    prefix = f"[{timestamp}] [{level:5}]"
    
    print(f"{color}{prefix}{Colors.RESET} {message} {Colors.DIM}{extra}{Colors.RESET}", flush=True)


def step(num: int, description: str) -> None:
    """Print a test step."""
    log("STEP", f"Step {num}: {description}")


def passed(message: str) -> None:
    """Print a pass message."""
    log("PASS", f"✓ {message}")


def failed(message: str) -> None:
    """Print a fail message."""
    log("FAIL", f"✗ {message}")


# =============================================================================
# Test Scenarios
# =============================================================================

async def run_weather_scenario(config: Config) -> bool:
    """
    Scenario: Purchase premium weather data through the gateway.
    
    Steps:
        1. Initialize MachPayClient with agent keypair
        2. Call the weather endpoint through the gateway
        3. Verify payment was processed (200 OK)
        4. Verify response contains premium data
        5. Flush telemetry
    
    Returns:
        True if scenario passed, False otherwise.
    """
    from machpay import MachPayClient
    from machpay.config import MachPayConfig
    
    log("INFO", "=" * 60)
    log("INFO", "Scenario: Purchase Premium Weather Data")
    log("INFO", "=" * 60)
    log("INFO", f"Target URL: {config.target_url}")
    
    # -------------------------------------------------------------------------
    # Step 1: Initialize Client
    # -------------------------------------------------------------------------
    step(1, "Initialize MachPayClient")
    
    try:
        agent_secret = config.load_agent_secret()
        log("DEBUG", f"Loaded agent secret: {agent_secret[:8]}...{agent_secret[-4:]}")
        
        client_config = MachPayConfig(
            agent_secret=agent_secret,
            network="devnet",
            rpc_url=config.rpc_url,
            receiver_url=config.receiver_url,
            gateway_url=config.target_url,
        )
        
        # Set API URL if available
        if hasattr(client_config, "api_url"):
            client_config.api_url = config.api_url
        
        client = MachPayClient(client_config)
        await client.initialize()
        
        passed(f"Client initialized. Agent: {client.address[:12]}...")
        
    except Exception as e:
        failed(f"Failed to initialize client: {e}")
        return False
    
    # -------------------------------------------------------------------------
    # Step 2: Attempt to buy weather data
    # -------------------------------------------------------------------------
    step(2, "Attempting to buy weather data...")
    
    start_time = time.perf_counter()
    
    try:
        log("INFO", "Calling pay_and_call()...")
        response = await client.pay_and_call(
            url=config.target_url,
            method="GET",
            timeout=config.timeout,
        )
        
        elapsed_ms = (time.perf_counter() - start_time) * 1000
        log("DEBUG", f"Response received", status=response.status_code, latency_ms=f"{elapsed_ms:.0f}")
        
    except Exception as e:
        elapsed_ms = (time.perf_counter() - start_time) * 1000
        failed(f"pay_and_call() failed after {elapsed_ms:.0f}ms: {e}")
        await client.close()
        return False
    
    # -------------------------------------------------------------------------
    # Step 3: Assert response status
    # -------------------------------------------------------------------------
    step(3, "Verify response status")
    
    if response.status_code != 200:
        failed(f"Expected status 200, got {response.status_code}")
        log("ERROR", f"Response body: {response.text[:500]}")
        await client.close()
        return False
    
    passed(f"Response status: {response.status_code}")
    
    # -------------------------------------------------------------------------
    # Step 4: Assert response content
    # -------------------------------------------------------------------------
    step(4, "Verify response contains premium data")
    
    try:
        data = response.json()
        log("DEBUG", f"Response JSON: {json.dumps(data, indent=2)[:200]}...")
        
        # Check for the premium_data_accessed status
        if data.get("status") != "premium_data_accessed":
            failed(f"Expected status='premium_data_accessed', got '{data.get('status')}'")
            await client.close()
            return False
        
        passed("Response contains: status='premium_data_accessed'")
        
        # Additional assertions (optional but recommended)
        if "temperature" in data:
            log("INFO", f"Temperature: {data['temperature']}°{data.get('unit', 'F')}")
        if "city" in data:
            log("INFO", f"City: {data['city']}")
        
    except json.JSONDecodeError as e:
        failed(f"Response is not valid JSON: {e}")
        await client.close()
        return False
    
    # -------------------------------------------------------------------------
    # Step 5: Flush telemetry
    # -------------------------------------------------------------------------
    step(5, "Flush telemetry and cleanup")
    
    try:
        await client.close()
        passed("Payment successful. Telemetry flushed.")
    except Exception as e:
        log("WARN", f"Warning during cleanup: {e}")
    
    # -------------------------------------------------------------------------
    # Summary
    # -------------------------------------------------------------------------
    log("INFO", "=" * 60)
    log("PASS", "🎉 SCENARIO PASSED: Premium weather data purchased successfully!")
    log("INFO", "=" * 60)
    
    return True


async def run_echo_scenario(config: Config) -> bool:
    """
    Scenario: Test POST request with echo endpoint.
    
    Returns:
        True if scenario passed, False otherwise.
    """
    from machpay import MachPayClient
    from machpay.config import MachPayConfig
    
    log("INFO", "=" * 60)
    log("INFO", "Scenario: Echo POST Request")
    log("INFO", "=" * 60)
    
    # Derive echo URL from target URL
    echo_url = config.target_url.replace("/weather", "/echo")
    log("INFO", f"Echo URL: {echo_url}")
    
    # Initialize client
    try:
        agent_secret = config.load_agent_secret()
        client_config = MachPayConfig(
            agent_secret=agent_secret,
            network="devnet",
            rpc_url=config.rpc_url,
            receiver_url=config.receiver_url,
        )
        client = MachPayClient(client_config)
        await client.initialize()
    except Exception as e:
        failed(f"Failed to initialize client: {e}")
        return False
    
    # Make POST request
    test_payload = {
        "message": "Hello from E2E test!",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "test_id": f"e2e_{int(time.time())}",
    }
    
    try:
        response = await client.pay_and_call(
            url=echo_url,
            method="POST",
            json=test_payload,
            timeout=config.timeout,
        )
        
        if response.status_code != 200:
            failed(f"Expected status 200, got {response.status_code}")
            await client.close()
            return False
        
        data = response.json()
        echoed = data.get("echo", {})
        
        if echoed.get("message") != test_payload["message"]:
            failed(f"Echo mismatch: expected '{test_payload['message']}', got '{echoed.get('message')}'")
            await client.close()
            return False
        
        passed("Echo response matches sent payload")
        
    except Exception as e:
        failed(f"Echo request failed: {e}")
        await client.close()
        return False
    
    await client.close()
    
    log("PASS", "🎉 SCENARIO PASSED: Echo endpoint working correctly!")
    return True


# =============================================================================
# Main Entry Point
# =============================================================================

async def run_single_iteration(config: Config) -> tuple[int, int]:
    """
    Run all scenarios once.
    
    Returns:
        Tuple of (passed_count, failed_count)
    """
    results: dict[str, bool] = {}
    
    # Scenario 1: Weather data purchase
    results["weather"] = await run_weather_scenario(config)
    
    # Scenario 2: Echo POST (optional - uncomment to enable)
    # results["echo"] = await run_echo_scenario(config)
    
    passed_count = sum(1 for v in results.values() if v)
    failed_count = sum(1 for v in results.values() if not v)
    
    return passed_count, failed_count


async def main() -> int:
    """
    Run all E2E scenarios.
    
    Returns:
        Exit code (0 = success, non-zero = failure)
    """
    print()
    log("INFO", "╔══════════════════════════════════════════════════════════╗")
    log("INFO", "║          MachPay E2E Scenario Runner                     ║")
    log("INFO", "╚══════════════════════════════════════════════════════════╝")
    print()
    
    # Load configuration
    try:
        config = Config()
        config.validate()
        log("INFO", "Configuration loaded", target=config.target_url)
        
        if config.continuous:
            log("INFO", f"🔄 CONTINUOUS MODE: Running every {config.interval}s (Ctrl+C to stop)")
    except ValueError as e:
        log("ERROR", f"Configuration error: {e}")
        return 2
    
    # Track overall stats for continuous mode
    total_passed = 0
    total_failed = 0
    iteration = 0
    
    try:
        while True:
            iteration += 1
            
            if config.continuous and iteration > 1:
                log("INFO", f"")
                log("INFO", f"{'─' * 60}")
                log("INFO", f"📍 Iteration #{iteration} | Total: ✅ {total_passed} / ❌ {total_failed}")
                log("INFO", f"{'─' * 60}")
            
            passed_count, failed_count = await run_single_iteration(config)
            total_passed += passed_count
            total_failed += failed_count
            
            # Print iteration summary
            print()
            log("INFO", "═" * 60)
            log("INFO", "TEST SUMMARY")
            log("INFO", "═" * 60)
            
            if passed_count > 0:
                print(f"  {Colors.GREEN}✓ PASSED{Colors.RESET} - weather")
            else:
                print(f"  {Colors.RED}✗ FAILED{Colors.RESET} - weather")
            
            print()
            log("INFO", f"Results: {passed_count} passed, {failed_count} failed")
            
            if failed_count > 0:
                log("FAIL", "Some scenarios failed!")
                if not config.continuous:
                    return 1
            else:
                log("PASS", "All scenarios passed! 🚀")
            
            # Exit if not continuous mode
            if not config.continuous:
                return 0
            
            # Continuous mode: show running stats and sleep
            log("INFO", f"")
            log("INFO", f"📊 Running Stats: {total_passed} passed, {total_failed} failed in {iteration} iterations")
            log("INFO", f"⏳ Next call in {config.interval}s... (Ctrl+C to stop)")
            
            await asyncio.sleep(config.interval)
            
    except KeyboardInterrupt:
        if config.continuous:
            print()
            log("INFO", f"")
            log("INFO", "═" * 60)
            log("INFO", "🛑 STOPPED BY USER")
            log("INFO", "═" * 60)
            log("INFO", f"Final Stats: {total_passed} passed, {total_failed} failed in {iteration} iterations")
            return 0
        else:
            log("WARN", "Test interrupted by user")
            return 130
    except Exception as e:
        log("ERROR", f"Unexpected error: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    try:
        exit_code = asyncio.run(main())
    except Exception as e:
        log("ERROR", f"Fatal error: {e}")
        exit_code = 1
    
    sys.exit(exit_code)

