"""
MachPay CLI - Main entry point.

This module implements the CLI commands for managing MachPay agents.

Commands:
    init    - Initialize a new agent keypair
    whoami  - Display agent identity information
    search  - Search for vendors (TODO)
    balance - Check wallet balance (TODO)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Optional

import click
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

if TYPE_CHECKING:
    from solders.keypair import Keypair

# Rich console for pretty output
console = Console()
error_console = Console(stderr=True, style="bold red")

# =============================================================================
# Configuration Paths
# =============================================================================

DEFAULT_CONFIG_DIR = Path.home() / ".config" / "machpay"
DEFAULT_CONFIG_FILE = DEFAULT_CONFIG_DIR / "config.toml"
DEFAULT_KEYPAIR_FILE = DEFAULT_CONFIG_DIR / "keypair.json"


def get_config_dir() -> Path:
    """Get the configuration directory, respecting XDG_CONFIG_HOME."""
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    if xdg_config:
        return Path(xdg_config) / "machpay"
    return DEFAULT_CONFIG_DIR


def get_config_file() -> Path:
    """Get the config file path."""
    return get_config_dir() / "config.toml"


def get_keypair_file() -> Path:
    """Get the keypair file path."""
    return get_config_dir() / "keypair.json"


# =============================================================================
# Configuration Loading/Saving
# =============================================================================

def load_config() -> Optional[dict]:
    """
    Load configuration from TOML file.
    
    Returns:
        Configuration dictionary or None if file doesn't exist.
    """
    config_file = get_config_file()
    if not config_file.exists():
        return None
    
    try:
        import toml
        return toml.load(config_file)
    except Exception as e:
        error_console.print(f"Error loading config: {e}")
        return None


def save_config(config: dict) -> bool:
    """
    Save configuration to TOML file.
    
    Args:
        config: Configuration dictionary to save.
        
    Returns:
        True if successful, False otherwise.
    """
    config_dir = get_config_dir()
    config_file = get_config_file()
    
    try:
        # Create directory if it doesn't exist
        config_dir.mkdir(parents=True, exist_ok=True)
        
        # Set restrictive permissions on directory
        config_dir.chmod(0o700)
        
        import toml
        with open(config_file, "w") as f:
            toml.dump(config, f)
        
        # Set restrictive permissions on config file
        config_file.chmod(0o600)
        return True
    except Exception as e:
        error_console.print(f"Error saving config: {e}")
        return False


def load_keypair_from_file() -> Optional["Keypair"]:
    """
    Load keypair from environment or file.
    
    Checks in order:
        1. MACHPAY_AGENT_SECRET environment variable
        2. AGENT_SECRET_PATH environment variable (path to file)
        3. Default keypair file (~/.config/machpay/keypair.json)
    
    Returns:
        Keypair instance or None if not found.
    """
    from machpay.auth.keypair import load_keypair
    
    # Check environment variable first
    agent_secret = os.environ.get("MACHPAY_AGENT_SECRET")
    if agent_secret:
        try:
            return load_keypair(agent_secret)
        except Exception as e:
            error_console.print(f"Error loading keypair from MACHPAY_AGENT_SECRET: {e}")
            return None
    
    # Check AGENT_SECRET_PATH environment variable
    secret_path = os.environ.get("AGENT_SECRET_PATH")
    if secret_path:
        path = Path(secret_path)
        if path.exists():
            try:
                secret = path.read_text().strip()
                return load_keypair(secret)
            except Exception as e:
                error_console.print(f"Error loading keypair from {secret_path}: {e}")
                return None
    
    # Fall back to default keypair file
    keypair_file = get_keypair_file()
    if not keypair_file.exists():
        return None
    
    try:
        secret = keypair_file.read_text().strip()
        return load_keypair(secret)
    except Exception as e:
        error_console.print(f"Error loading keypair: {e}")
        return None


def save_keypair_to_file(keypair: "Keypair") -> bool:
    """
    Save keypair to the default keypair file as JSON array.
    
    Args:
        keypair: Keypair to save.
        
    Returns:
        True if successful, False otherwise.
    """
    import json
    
    keypair_file = get_keypair_file()
    config_dir = get_config_dir()
    
    try:
        # Create directory if it doesn't exist
        config_dir.mkdir(parents=True, exist_ok=True)
        config_dir.chmod(0o700)
        
        # Save as JSON array (64 bytes)
        keypair_bytes = list(bytes(keypair))
        with open(keypair_file, "w") as f:
            json.dump(keypair_bytes, f)
        
        # Set restrictive permissions (owner read/write only)
        keypair_file.chmod(0o600)
        return True
    except Exception as e:
        error_console.print(f"Error saving keypair: {e}")
        return False


# =============================================================================
# CLI Group
# =============================================================================

@click.group()
@click.version_option(package_name="machpay")
def main() -> None:
    """
    MachPay CLI - Manage your AI Agent identity and payments.
    
    \b
    Quick Start:
      $ machpay init        # Create a new agent keypair
      $ machpay whoami      # Show your agent identity
      $ machpay search      # Find vendors to pay
      $ machpay balance     # Check your wallet balance
    
    Configuration is stored in ~/.config/machpay/
    """
    pass


# =============================================================================
# init Command
# =============================================================================

@main.command()
@click.option(
    "--force", "-f",
    is_flag=True,
    help="Overwrite existing keypair if it exists"
)
@click.option(
    "--network",
    type=click.Choice(["devnet", "mainnet-beta", "testnet", "localnet"]),
    default="devnet",
    help="Solana network to use (default: devnet)"
)
def init(force: bool, network: str) -> None:
    """
    Initialize a new MachPay agent.
    
    Generates a new Ed25519 keypair and saves it to ~/.config/machpay/keypair.json.
    The keypair is used to sign payment requests and identify your agent.
    
    \b
    Examples:
      $ machpay init                    # Create new agent on devnet
      $ machpay init --network mainnet  # Create for mainnet
      $ machpay init --force            # Overwrite existing keypair
    """
    from solders.keypair import Keypair as SoldersKeypair
    
    config_file = get_config_file()
    keypair_file = get_keypair_file()
    
    # Check if already initialized
    if keypair_file.exists() and not force:
        error_console.print(
            f"[yellow]Agent already initialized![/yellow]\n"
            f"Keypair exists at: {keypair_file}\n"
            f"Use --force to overwrite."
        )
        
        # Show existing identity
        keypair = load_keypair_from_file()
        if keypair:
            console.print(f"\nExisting Agent: [cyan]{keypair.pubkey()}[/cyan]")
        
        sys.exit(1)
    
    # Generate new keypair
    console.print("[dim]Generating new Ed25519 keypair...[/dim]")
    keypair = SoldersKeypair()
    pubkey = str(keypair.pubkey())
    
    # Save keypair
    if not save_keypair_to_file(keypair):
        error_console.print("Failed to save keypair!")
        sys.exit(1)
    
    # Create default config
    config = {
        "agent": {
            "public_key": pubkey,
        },
        "network": {
            "name": network,
            "rpc_url": _get_default_rpc(network),
        },
        "machpay": {
            "receiver_url": "https://telemetry.machpay.xyz",
            "api_url": "https://api.machpay.xyz",
        },
    }
    
    if not save_config(config):
        error_console.print("Failed to save config!")
        sys.exit(1)
    
    # Success output
    console.print()
    console.print(Panel.fit(
        f"[bold green]✓ Agent Initialized![/bold green]\n\n"
        f"[bold]Public Key:[/bold] [cyan]{pubkey}[/cyan]\n"
        f"[bold]Network:[/bold] {network}\n"
        f"[bold]Config:[/bold] {config_file}\n"
        f"[bold]Keypair:[/bold] {keypair_file}",
        title="🚀 MachPay Agent",
        border_style="green",
    ))
    
    # Security warning
    console.print()
    console.print(
        "[yellow]⚠️  Keep your keypair.json file secure![/yellow]\n"
        "[dim]Anyone with access to this file can control your agent.[/dim]"
    )
    
    # Next steps
    console.print()
    console.print("[bold]Next Steps:[/bold]")
    console.print("  1. Fund your agent wallet with SOL (for gas) and USDC (for payments)")
    console.print("  2. Run [cyan]machpay search[/cyan] to find vendors")
    console.print("  3. Use the SDK in your code to make payments")


def _get_default_rpc(network: str) -> str:
    """Get default RPC URL for a network."""
    rpc_urls = {
        "mainnet-beta": "https://api.mainnet-beta.solana.com",
        "devnet": "https://api.devnet.solana.com",
        "testnet": "https://api.testnet.solana.com",
        "localnet": "http://localhost:8899",
    }
    return rpc_urls.get(network, "https://api.devnet.solana.com")


# =============================================================================
# whoami Command
# =============================================================================

@main.command()
@click.option(
    "--json", "output_json",
    is_flag=True,
    help="Output as JSON"
)
def whoami(output_json: bool) -> None:
    """
    Display agent identity information.
    
    Shows the agent's public key, configuration path, and network settings.
    
    \b
    Examples:
      $ machpay whoami         # Pretty printed output
      $ machpay whoami --json  # JSON output for scripting
    """
    import json as json_lib
    
    config = load_config()
    keypair = load_keypair_from_file()
    
    if keypair is None:
        error_console.print(
            "[red]No agent initialized![/red]\n"
            "Run [cyan]machpay init[/cyan] to create a new agent."
        )
        sys.exit(1)
    
    pubkey = str(keypair.pubkey())
    config_file = get_config_file()
    keypair_file = get_keypair_file()
    
    # Get network info from config
    network = "devnet"
    rpc_url = "https://api.devnet.solana.com"
    if config:
        network = config.get("network", {}).get("name", network)
        rpc_url = config.get("network", {}).get("rpc_url", rpc_url)
    
    if output_json:
        # JSON output for scripting
        output = {
            "public_key": pubkey,
            "network": network,
            "rpc_url": rpc_url,
            "config_file": str(config_file),
            "keypair_file": str(keypair_file),
        }
        click.echo(json_lib.dumps(output, indent=2))
    else:
        # Pretty output
        table = Table(show_header=False, box=None, padding=(0, 2))
        table.add_column("Key", style="bold")
        table.add_column("Value", style="cyan")
        
        table.add_row("Public Key", pubkey)
        table.add_row("Network", network)
        table.add_row("RPC URL", rpc_url)
        table.add_row("Config", str(config_file))
        table.add_row("Keypair", str(keypair_file))
        
        console.print()
        console.print(Panel(table, title="🤖 Agent Identity", border_style="blue"))
        console.print()


# =============================================================================
# search Command
# =============================================================================

@main.command()
@click.argument("query", required=False)
@click.option(
    "--limit", "-n",
    default=10,
    help="Maximum number of results (default: 10)"
)
def search(query: Optional[str], limit: int) -> None:
    """
    Search for vendors in the MachPay network.
    
    Searches by service name, description, or category.
    
    \b
    Examples:
      $ machpay search "image generation"
      $ machpay search llm --limit 5
    """
    import asyncio
    
    if not query:
        console.print("[yellow]Usage: machpay search <query>[/yellow]")
        console.print("Example: machpay search 'image generation'")
        return
    
    keypair = load_keypair_from_file()
    if keypair is None:
        error_console.print(
            "[red]No agent initialized![/red]\n"
            "Run [cyan]machpay init[/cyan] to create a new agent."
        )
        sys.exit(1)
    
    console.print(f"[dim]Searching for vendors matching '{query}'...[/dim]")
    console.print()
    
    async def do_search() -> None:
        from machpay.client import MachPayClient, VendorSearchResult
        
        # Build config from saved settings
        config = _build_config_from_files()
        if config is None:
            error_console.print("[red]Failed to load configuration[/red]")
            return
        
        try:
            async with MachPayClient(config) as client:
                vendors = await client.search_vendors(query, limit=limit)
                _display_vendor_results(vendors)
        except Exception as e:
            error_console.print(f"[red]Search failed: {e}[/red]")
    
    asyncio.run(do_search())


def _display_vendor_results(vendors: list) -> None:
    """Display vendor search results in a table."""
    if not vendors:
        console.print("[yellow]No vendors found matching your query.[/yellow]")
        return
    
    table = Table(title=f"🔍 Found {len(vendors)} Vendor(s)")
    table.add_column("ID", style="dim", width=4)
    table.add_column("Service Name", style="cyan", min_width=20)
    table.add_column("Base URL", style="dim", max_width=35)
    table.add_column("Price/Call", justify="right", style="green")
    table.add_column("Reliability", justify="right")
    
    for v in vendors:
        # Format reliability with color based on value
        reliability = v.success_rate
        if reliability >= 99:
            rel_style = "green"
        elif reliability >= 95:
            rel_style = "yellow"
        else:
            rel_style = "red"
        
        # Truncate URL if too long
        base_url = v.base_url
        if len(base_url) > 32:
            base_url = base_url[:29] + "..."
        
        table.add_row(
            str(v.vendor_id),
            v.service_name,
            base_url,
            f"${v.price_per_call:.4f}",
            f"[{rel_style}]{reliability:.1f}%[/{rel_style}]",
        )
    
    console.print(table)
    console.print()
    console.print("[dim]Use 'machpay pay <vendor_url>' to make a payment.[/dim]")


# =============================================================================
# balance Command
# =============================================================================

@main.command()
@click.option(
    "--json", "output_json",
    is_flag=True,
    help="Output as JSON"
)
def balance(output_json: bool) -> None:
    """
    Check agent wallet balance.
    
    Shows SOL and USDC balances for the agent's wallet.
    
    \b
    Examples:
      $ machpay balance         # Pretty printed output
      $ machpay balance --json  # JSON output for scripting
    """
    import asyncio
    import json as json_lib
    
    keypair = load_keypair_from_file()
    
    if keypair is None:
        error_console.print(
            "[red]No agent initialized![/red]\n"
            "Run [cyan]machpay init[/cyan] to create a new agent."
        )
        sys.exit(1)
    
    pubkey = str(keypair.pubkey())
    
    async def fetch_balance() -> None:
        from machpay.client import MachPayClient
        
        # Build config from saved settings
        config = _build_config_from_files()
        if config is None:
            error_console.print("[red]Failed to load configuration[/red]")
            return
        
        try:
            async with MachPayClient(config) as client:
                wallet = await client.get_wallet_balance()
                
                if output_json:
                    output = {
                        "wallet": pubkey,
                        "sol": {
                            "balance": wallet.sol_balance,
                            "lamports": wallet.sol_lamports,
                            "low": wallet.is_low_sol,
                        },
                        "usdc": {
                            "balance": wallet.usdc_balance,
                            "atomic": wallet.usdc_atomic,
                            "low": wallet.is_low_usdc,
                        },
                    }
                    click.echo(json_lib.dumps(output, indent=2))
                else:
                    _display_balance(pubkey, wallet)
                    
        except Exception as e:
            error_console.print(f"[red]Failed to fetch balance: {e}[/red]")
            console.print("[dim]Check your network connection and RPC URL.[/dim]")
    
    asyncio.run(fetch_balance())


def _display_balance(pubkey: str, wallet) -> None:
    """Display wallet balance with warnings."""
    from rich.text import Text
    
    # Build balance display
    sol_text = f"{wallet.sol_balance:.4f} SOL"
    usdc_text = f"${wallet.usdc_balance:.2f} USDC"
    
    # Create table
    table = Table(show_header=False, box=None, padding=(0, 2))
    table.add_column("Label", style="bold")
    table.add_column("Value")
    
    table.add_row("Wallet", f"[cyan]{pubkey}[/cyan]")
    table.add_row("", "")
    
    # SOL row with warning
    if wallet.is_low_sol:
        table.add_row("SOL", f"[red]{sol_text}[/red] ⚠️")
    else:
        table.add_row("SOL", f"[green]{sol_text}[/green]")
    
    # USDC row with warning
    if wallet.is_low_usdc:
        table.add_row("USDC", f"[yellow]{usdc_text}[/yellow] ⚠️")
    else:
        table.add_row("USDC", f"[green]{usdc_text}[/green]")
    
    console.print()
    console.print(Panel(table, title="💰 Wallet Balance", border_style="blue"))
    
    # Display warnings
    warnings = []
    if wallet.is_low_sol:
        warnings.append("• [red]Low SOL balance![/red] Top up for transaction fees.")
    if wallet.is_low_usdc:
        warnings.append("• [yellow]Low USDC balance.[/yellow] Consider adding funds for payments.")
    
    if warnings:
        console.print()
        for w in warnings:
            console.print(w)
    
    console.print()


def _build_config_from_files():
    """Build MachPayConfig from environment or saved config files."""
    from machpay.config import MachPayConfig
    
    config_data = load_config()
    
    # Get agent secret from environment or file
    agent_secret = os.environ.get("MACHPAY_AGENT_SECRET")
    
    if not agent_secret:
        # Check AGENT_SECRET_PATH environment variable
        secret_path = os.environ.get("AGENT_SECRET_PATH")
        if secret_path:
            path = Path(secret_path)
            if path.exists():
                agent_secret = path.read_text().strip()
    
    if not agent_secret:
        # Fall back to default keypair file
        keypair_file = get_keypair_file()
        if not keypair_file.exists():
            return None
        agent_secret = keypair_file.read_text().strip()
    
    # Get network settings from environment or config
    network = os.environ.get("MACHPAY_NETWORK", "devnet")
    rpc_url = os.environ.get("MACHPAY_RPC_URL", "https://api.devnet.solana.com")
    receiver_url = os.environ.get("MACHPAY_RECEIVER_URL", "https://telemetry.machpay.xyz")
    api_url = os.environ.get("MACHPAY_API_URL", os.environ.get("API_URL", "https://api.machpay.xyz"))
    
    if config_data:
        network = config_data.get("network", {}).get("name", network)
        rpc_url = config_data.get("network", {}).get("rpc_url", rpc_url)
        receiver_url = config_data.get("machpay", {}).get("receiver_url", receiver_url)
        api_url = config_data.get("machpay", {}).get("api_url", api_url)
    
    try:
        return MachPayConfig(
            agent_secret=agent_secret,
            network=network,
            rpc_url=rpc_url,
            receiver_url=receiver_url,
            api_url=api_url,
        )
    except Exception as e:
        error_console.print(f"[red]Error loading config: {e}[/red]")
        return None


# =============================================================================
# link Command
# =============================================================================

@main.command()
@click.option(
    "--api-url",
    default=None,
    help="Override the MachPay API URL"
)
def link(api_url: Optional[str]) -> None:
    """
    Link this agent to your MachPay account.
    
    Generates a linking code to associate this agent with your
    user account on the MachPay Console dashboard.
    
    \b
    Steps:
      1. Run 'machpay link' to get a code
      2. Visit the displayed URL
      3. Your agent will be linked to your account
    
    \b
    Examples:
      $ machpay link
      $ machpay link --api-url http://localhost:8081
    """
    import asyncio
    
    keypair = load_keypair_from_file()
    
    if keypair is None:
        error_console.print(
            "[red]No agent initialized![/red]\n"
            "Run [cyan]machpay init[/cyan] to create a new agent."
        )
        sys.exit(1)
    
    pubkey = str(keypair.pubkey())
    
    console.print(f"[dim]Agent: {pubkey[:16]}...{pubkey[-8:]}[/dim]")
    console.print()
    console.print("[dim]Requesting linking code...[/dim]")
    
    async def do_link() -> None:
        from machpay.client import MachPayClient
        
        # Build config from saved settings
        config = _build_config_from_files()
        if config is None:
            error_console.print("[red]Failed to load configuration[/red]")
            sys.exit(1)
        
        # Override API URL if provided
        if api_url:
            config = config.model_copy(update={"api_url": api_url})
        
        try:
            async with MachPayClient(config) as client:
                result = await client.initiate_link()
                
                console.print()
                
                # Beautiful link output
                console.print(Panel.fit(
                    f"[bold cyan]🔗 To link this agent, visit:[/bold cyan]\n\n"
                    f"[link={result.url}]{result.url}[/link]\n\n"
                    f"[bold]Code:[/bold] [yellow]{result.code}[/yellow]\n"
                    f"[dim]Expires in {result.expires_in // 60} minutes[/dim]",
                    title="🤖 Agent Linking",
                    border_style="cyan",
                    padding=(1, 2),
                ))
                
                console.print()
                console.print(
                    "[dim]After visiting the URL, your agent will appear in your MachPay Console dashboard.[/dim]"
                )
                
        except Exception as e:
            error_message = str(e)
            if "409" in error_message or "already linked" in error_message.lower():
                console.print(
                    "[yellow]⚠️  This agent is already linked to a user account.[/yellow]"
                )
            else:
                error_console.print(f"[red]Failed to generate linking code: {e}[/red]")
                console.print("[dim]Check your network connection and API URL.[/dim]")
                sys.exit(1)
    
    asyncio.run(do_link())


# =============================================================================
# deposit Command
# =============================================================================

@main.command()
@click.argument("amount", type=float)
@click.option(
    "--json", "output_json",
    is_flag=True,
    help="Output as JSON"
)
def deposit(amount: float, output_json: bool) -> None:
    """
    Deposit USDC into your on-chain bond.
    
    Locks funds as collateral that Gateways require for payment validation.
    
    AMOUNT is in USDC (e.g., 10 for 10 USDC, 0.5 for 0.5 USDC).
    
    \b
    Examples:
      $ machpay deposit 10       # Deposit 10 USDC
      $ machpay deposit 0.001    # Deposit 0.001 USDC (1000 atomic)
    """
    import asyncio
    import json as json_lib
    
    if amount <= 0:
        error_console.print("[red]Amount must be positive[/red]")
        sys.exit(1)
    
    keypair = load_keypair_from_file()
    if keypair is None:
        error_console.print(
            "[red]No agent initialized![/red]\n"
            "Run [cyan]machpay init[/cyan] to create a new agent."
        )
        sys.exit(1)
    
    # Convert to atomic units (1 USDC = 1,000,000 atomic)
    amount_atomic = int(amount * 1_000_000)
    
    console.print(f"[dim]Depositing {amount:.6f} USDC ({amount_atomic:,} atomic units)...[/dim]")
    console.print()
    
    async def do_deposit() -> None:
        from machpay.bond import BondManager, format_usdc
        
        config = _build_config_from_files()
        if config is None:
            error_console.print("[red]Failed to load configuration[/red]")
            sys.exit(1)
        
        bond = BondManager(config)
        
        try:
            # Get balance before
            balance_before = await bond.get_on_chain_balance()
            
            # Perform deposit
            signature = await bond.deposit(amount_atomic)
            
            # Get balance after
            balance_after = await bond.get_on_chain_balance()
            
            if output_json:
                output = {
                    "success": True,
                    "signature": signature,
                    "amount_atomic": amount_atomic,
                    "balance_before": balance_before,
                    "balance_after": balance_after,
                }
                click.echo(json_lib.dumps(output, indent=2))
            else:
                # Simple success message
                console.print(f"\n[bold green]✅ Successfully deposited {amount:.6g} USDC. Tx: {signature}[/bold green]\n")
                # Detailed panel
                console.print(Panel.fit(
                    f"[bold]Amount:[/bold] {format_usdc(amount_atomic)}\n"
                    f"[bold]Before:[/bold] {format_usdc(balance_before)}\n"
                    f"[bold]After:[/bold]  [green]{format_usdc(balance_after)}[/green]",
                    title="💎 Bond Deposit",
                    border_style="green",
                ))
        except Exception as e:
            if output_json:
                output = {"success": False, "error": str(e)}
                click.echo(json_lib.dumps(output, indent=2))
            else:
                error_console.print(f"[red]Deposit failed: {e}[/red]")
            sys.exit(1)
        finally:
            await bond.close()
    
    asyncio.run(do_deposit())


# =============================================================================
# withdraw Command
# =============================================================================

@main.command()
@click.argument("amount", type=float)
@click.option(
    "--json", "output_json",
    is_flag=True,
    help="Output as JSON"
)
def withdraw(amount: float, output_json: bool) -> None:
    """
    Withdraw USDC from your on-chain bond.
    
    Unlocks collateral from the GlobalBond vault back to your wallet.
    
    AMOUNT is in USDC (e.g., 10 for 10 USDC, 0.5 for 0.5 USDC).
    
    \b
    Examples:
      $ machpay withdraw 5       # Withdraw 5 USDC
      $ machpay withdraw 0.001   # Withdraw 0.001 USDC
    """
    import asyncio
    import json as json_lib
    
    if amount <= 0:
        error_console.print("[red]Amount must be positive[/red]")
        sys.exit(1)
    
    keypair = load_keypair_from_file()
    if keypair is None:
        error_console.print(
            "[red]No agent initialized![/red]\n"
            "Run [cyan]machpay init[/cyan] to create a new agent."
        )
        sys.exit(1)
    
    # Convert to atomic units
    amount_atomic = int(amount * 1_000_000)
    
    console.print(f"[dim]Withdrawing {amount:.6f} USDC ({amount_atomic:,} atomic units)...[/dim]")
    console.print()
    
    async def do_withdraw() -> None:
        from machpay.bond import BondManager, format_usdc
        
        config = _build_config_from_files()
        if config is None:
            error_console.print("[red]Failed to load configuration[/red]")
            sys.exit(1)
        
        bond = BondManager(config)
        
        try:
            # Get balance before
            balance_before = await bond.get_on_chain_balance()
            
            # Perform withdraw
            signature = await bond.withdraw(amount_atomic)
            
            # Get balance after
            balance_after = await bond.get_on_chain_balance()
            
            if output_json:
                output = {
                    "success": True,
                    "signature": signature,
                    "amount_atomic": amount_atomic,
                    "balance_before": balance_before,
                    "balance_after": balance_after,
                }
                click.echo(json_lib.dumps(output, indent=2))
            else:
                console.print(Panel.fit(
                    f"[bold green]✓ Withdrawal Successful![/bold green]\n\n"
                    f"[bold]Amount:[/bold] {format_usdc(amount_atomic)}\n"
                    f"[bold]Before:[/bold] {format_usdc(balance_before)}\n"
                    f"[bold]After:[/bold]  [yellow]{format_usdc(balance_after)}[/yellow]\n\n"
                    f"[dim]Signature: {signature[:32]}...[/dim]",
                    title="💸 Bond Withdrawal",
                    border_style="yellow",
                ))
        except Exception as e:
            if output_json:
                output = {"success": False, "error": str(e)}
                click.echo(json_lib.dumps(output, indent=2))
            else:
                error_console.print(f"[red]Withdrawal failed: {e}[/red]")
            sys.exit(1)
        finally:
            await bond.close()
    
    asyncio.run(do_withdraw())


# =============================================================================
# bond Command
# =============================================================================

@main.command()
@click.option(
    "--json", "output_json",
    is_flag=True,
    help="Output as JSON"
)
def bond(output_json: bool) -> None:
    """
    Show on-chain bond status.
    
    Displays the agent's on-chain bond balance and account information.
    This is the collateral locked in the GlobalBond vault.
    
    \b
    Examples:
      $ machpay bond           # Pretty printed output
      $ machpay bond --json    # JSON output for scripting
    """
    import asyncio
    import json as json_lib
    
    keypair = load_keypair_from_file()
    if keypair is None:
        error_console.print(
            "[red]No agent initialized![/red]\n"
            "Run [cyan]machpay init[/cyan] to create a new agent."
        )
        sys.exit(1)
    
    pubkey = str(keypair.pubkey())
    
    async def fetch_bond() -> None:
        from machpay.bond import BondManager, format_usdc
        
        config = _build_config_from_files()
        if config is None:
            error_console.print("[red]Failed to load configuration[/red]")
            sys.exit(1)
        
        bond_manager = BondManager(config)
        
        try:
            # Fetch account data
            agent_account = await bond_manager.get_agent_account()
            global_bond = await bond_manager.get_global_bond()
            usdc_balance = await bond_manager.get_usdc_balance()
            sol_balance = await bond_manager.get_sol_balance()
            
            # Get PDA addresses
            agent_pda, _ = bond_manager.get_agent_pda()
            global_bond_pda, _ = bond_manager.get_global_bond_pda()
            
            if output_json:
                output = {
                    "agent": {
                        "pubkey": pubkey,
                        "pda": str(agent_pda),
                        "registered": agent_account is not None,
                        "bond_balance": agent_account.bond_balance if agent_account else 0,
                        "last_settled_nonce": agent_account.last_settled_nonce if agent_account else 0,
                        "settled_cumulative": agent_account.settled_cumulative_amount if agent_account else 0,
                    },
                    "wallet": {
                        "sol_lamports": sol_balance,
                        "usdc_atomic": usdc_balance,
                    },
                    "global_bond": {
                        "pda": str(global_bond_pda),
                        "initialized": global_bond is not None,
                        "total_staked": global_bond.total_staked if global_bond else 0,
                        "mint": str(global_bond.mint) if global_bond else None,
                    },
                    "program_id": str(bond_manager.program_id),
                    "usdc_mint": str(bond_manager.usdc_mint),
                }
                click.echo(json_lib.dumps(output, indent=2))
            else:
                _display_bond_status(
                    pubkey, agent_pda, agent_account, 
                    global_bond_pda, global_bond,
                    usdc_balance, sol_balance,
                    bond_manager.program_id
                )
                
        except Exception as e:
            error_console.print(f"[red]Failed to fetch bond status: {e}[/red]")
            console.print("[dim]Check your network connection and RPC URL.[/dim]")
            sys.exit(1)
        finally:
            await bond_manager.close()
    
    asyncio.run(fetch_bond())


# =============================================================================
# bond-balance Command (Simple balance check)
# =============================================================================

@main.command("bond-balance")
@click.option(
    "--json", "output_json",
    is_flag=True,
    help="Output as JSON"
)
def bond_balance(output_json: bool) -> None:
    """
    Show on-chain bond balance (simple output).
    
    Quick way to check your bond balance without full account details.
    
    \b
    Examples:
      $ machpay bond-balance           # Human-readable output
      $ machpay bond-balance --json    # JSON output for scripting
    """
    import asyncio
    import json as json_lib
    
    keypair = load_keypair_from_file()
    if keypair is None:
        error_console.print(
            "[red]No agent initialized![/red]\n"
            "Run [cyan]machpay init[/cyan] to create a new agent."
        )
        sys.exit(1)
    
    async def fetch_balance() -> None:
        from machpay.bond import BondManager, format_usdc
        
        config = _build_config_from_files()
        if config is None:
            error_console.print("[red]Failed to load configuration[/red]")
            sys.exit(1)
        
        bond_manager = BondManager(config)
        
        try:
            balance = await bond_manager.get_on_chain_balance()
            
            if output_json:
                output = {
                    "bond_balance_atomic": balance,
                    "bond_balance_usdc": balance / 1_000_000,
                }
                click.echo(json_lib.dumps(output, indent=2))
            else:
                console.print(f"🏛️  On-Chain Bond: [bold green]{format_usdc(balance)}[/bold green]")
                
        except Exception as e:
            error_console.print(f"[red]Failed to fetch bond balance: {e}[/red]")
            sys.exit(1)
        finally:
            await bond_manager.close()
    
    asyncio.run(fetch_balance())


def _display_bond_status(
    pubkey: str, 
    agent_pda, 
    agent_account,
    global_bond_pda,
    global_bond,
    usdc_balance: int,
    sol_balance: int,
    program_id,
) -> None:
    """Display bond status in a nice table."""
    from machpay.bond import format_usdc
    
    console.print()
    
    # Agent Account Status
    if agent_account:
        bond_text = format_usdc(agent_account.bond_balance)
        if agent_account.bond_balance > 0:
            bond_color = "green"
        else:
            bond_color = "yellow"
        
        table = Table(show_header=False, box=None, padding=(0, 2))
        table.add_column("Label", style="bold")
        table.add_column("Value")
        
        table.add_row("Agent Pubkey", f"[cyan]{pubkey[:16]}...{pubkey[-8:]}[/cyan]")
        table.add_row("Agent PDA", f"[dim]{str(agent_pda)[:16]}...{str(agent_pda)[-8:]}[/dim]")
        table.add_row("", "")
        table.add_row("Bond Balance", f"[{bond_color}]{bond_text}[/{bond_color}]")
        table.add_row("Wallet USDC", f"{format_usdc(usdc_balance)}")
        table.add_row("Wallet SOL", f"{sol_balance / 1e9:.4f} SOL")
        table.add_row("", "")
        table.add_row("Last Nonce", str(agent_account.last_settled_nonce))
        table.add_row("Total Settled", format_usdc(agent_account.settled_cumulative_amount))
        
        console.print(Panel(table, title="💎 On-Chain Bond Status", border_style="blue"))
    else:
        console.print(Panel.fit(
            f"[yellow]⚠️  Agent not registered on-chain[/yellow]\n\n"
            f"Agent: [cyan]{pubkey[:20]}...[/cyan]\n\n"
            f"[dim]To deposit a bond, you first need to register your agent "
            f"on-chain. This happens automatically when you make your first deposit.[/dim]",
            title="💎 Bond Status",
            border_style="yellow",
        ))
    
    # GlobalBond status
    if global_bond:
        console.print()
        console.print(f"[dim]GlobalBond: {format_usdc(global_bond.total_staked)} total staked[/dim]")
        console.print(f"[dim]Program: {str(program_id)[:16]}...[/dim]")
    
    console.print()


# =============================================================================
# Entry Point
# =============================================================================

if __name__ == "__main__":
    main()

