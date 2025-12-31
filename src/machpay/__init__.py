"""
MachPay Python SDK - Official SDK for AI Agents.

This SDK enables autonomous AI agents to:
- Pay for API services using the x402 protocol
- Emit telemetry to MachPay Receiver
- Track spending and prevent insolvency
- Discover vendors via MCP manifests

Example:
    >>> from machpay import MachPayClient
    >>> async with MachPayClient.from_env() as client:
    ...     balance = await client.get_balance()
    ...     print(f"Balance: {balance:.4f} SOL")
"""

from __future__ import annotations

__version__ = "0.1.0"
__author__ = "MachPay Team"
__email__ = "sdk@machpay.xyz"

# Configuration
from machpay.config import MachPayConfig

# Client
from machpay.client import MachPayClient, VendorSearchResult, WalletBalance

# Discovery
from machpay.discovery import (
    DiscoveryClient,
    VendorInfo,
    VendorMetrics,
    VendorPricing,
    VendorEndpoint,
    SearchResult,
    CategoryInfo,
    QuickSearchResult,
    HealthCheck,
)

# Bond Management
from machpay.bond import BondManager, AgentAccountData, GlobalBondData, format_usdc, parse_usdc

# Auth & Signing
from machpay.auth import (
    PaymentIntent,
    PaymentSigner,
    get_public_key,
    keypair_to_base58,
    load_keypair,
)

# Exceptions
from machpay.exceptions import (
    ConfigurationError,
    DeadlineExpiredError,
    GatewayUnreachableError,
    InsufficientFundsError,
    MachPayError,
    PaymentError,
    PaymentRejectedError,
    PaymentRequiredError,
)

__all__ = [
    # Version
    "__version__",
    # Client
    "MachPayClient",
    "WalletBalance",
    "VendorSearchResult",
    # Config
    "MachPayConfig",
    # Discovery
    "DiscoveryClient",
    "VendorInfo",
    "VendorMetrics",
    "VendorPricing",
    "VendorEndpoint",
    "SearchResult",
    "CategoryInfo",
    "QuickSearchResult",
    "HealthCheck",
    # Bond Management
    "BondManager",
    "AgentAccountData",
    "GlobalBondData",
    "format_usdc",
    "parse_usdc",
    # Auth
    "load_keypair",
    "keypair_to_base58",
    "get_public_key",
    "PaymentSigner",
    "PaymentIntent",
    # Exceptions
    "MachPayError",
    "ConfigurationError",
    "PaymentError",
    "PaymentRequiredError",
    "PaymentRejectedError",
    "InsufficientFundsError",
    "DeadlineExpiredError",
    "GatewayUnreachableError",
]
