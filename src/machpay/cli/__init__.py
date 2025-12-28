"""
MachPay CLI - Command-line interface for AI Agent management.

Usage:
    $ machpay init          # Initialize a new agent keypair
    $ machpay whoami        # Show agent identity
    $ machpay search        # Search for vendors
    $ machpay balance       # Check wallet balance

Configuration is stored in ~/.config/machpay/config.toml
"""

from machpay.cli.main import main

__all__ = ["main"]

