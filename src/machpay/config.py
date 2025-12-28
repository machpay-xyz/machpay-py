"""
MachPay SDK Configuration.

Loads configuration from environment variables prefixed with MACHPAY_.

Example:
    >>> from machpay.config import MachPayConfig
    >>> config = MachPayConfig.from_env()
    >>> print(config.rpc_url)
    >>> print(config.network)
"""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Network(str, Enum):
    """Solana network to connect to."""

    MAINNET = "mainnet-beta"
    DEVNET = "devnet"
    TESTNET = "testnet"
    LOCALNET = "localnet"


class MachPayConfig(BaseSettings):
    """
    MachPay SDK configuration.
    
    Loads from environment variables prefixed with MACHPAY_.
    
    Environment Variables:
        MACHPAY_AGENT_SECRET: Base58 or JSON array private key (required)
        MACHPAY_GATEWAY_URL: Gateway URL for payments (optional)
        MACHPAY_RECEIVER_URL: MachPay telemetry receiver
        MACHPAY_RPC_URL: Solana RPC endpoint
        MACHPAY_NETWORK: Solana network (devnet, mainnet-beta, testnet, localnet)
    
    Example:
        >>> import os
        >>> os.environ["MACHPAY_AGENT_SECRET"] = "your-base58-private-key"
        >>> config = MachPayConfig.from_env()
    """

    model_config = SettingsConfigDict(
        env_prefix="MACHPAY_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ==========================================================================
    # Identity (Required)
    # ==========================================================================
    agent_secret: str = Field(
        ...,  # Required field
        description="Agent private key as Base58 string or JSON array of bytes",
    )

    # ==========================================================================
    # Network Configuration
    # ==========================================================================
    network: str = Field(
        default="devnet",
        description="Solana network: devnet, mainnet-beta, testnet, or localnet",
    )

    rpc_url: str = Field(
        default="https://api.devnet.solana.com",
        description="Solana RPC endpoint",
    )

    # ==========================================================================
    # Service URLs
    # ==========================================================================
    gateway_url: Optional[str] = Field(
        default=None,
        description="Gateway URL for x402 payments (optional, discovered dynamically)",
    )

    receiver_url: str = Field(
        default="https://telemetry.machpay.xyz",
        description="MachPay Receiver URL for telemetry",
    )

    api_url: str = Field(
        default="https://api.machpay.xyz",
        description="MachPay API URL for vendor discovery and management",
    )

    # ==========================================================================
    # Validators
    # ==========================================================================
    @field_validator("network")
    @classmethod
    def validate_network(cls, v: str) -> str:
        """Validate network is a known value."""
        valid_networks = {"devnet", "mainnet-beta", "testnet", "localnet"}
        if v not in valid_networks:
            raise ValueError(
                f"Invalid network '{v}'. Must be one of: {', '.join(sorted(valid_networks))}"
            )
        return v

    @field_validator("rpc_url")
    @classmethod
    def validate_rpc_url(cls, v: str, info) -> str:
        """Set default RPC URL based on network if using default."""
        # If user provided a custom RPC URL, use it
        if v != "https://api.devnet.solana.com":
            return v
        
        # Otherwise, set based on network
        network = info.data.get("network", "devnet")
        rpc_urls = {
            "mainnet-beta": "https://api.mainnet-beta.solana.com",
            "devnet": "https://api.devnet.solana.com",
            "testnet": "https://api.testnet.solana.com",
            "localnet": "http://localhost:8899",
        }
        return rpc_urls.get(network, v)

    # ==========================================================================
    # Properties
    # ==========================================================================
    @property
    def is_mainnet(self) -> bool:
        """Check if configured for mainnet."""
        return self.network == "mainnet-beta"

    @property
    def is_devnet(self) -> bool:
        """Check if configured for devnet."""
        return self.network == "devnet"

    @property
    def is_localnet(self) -> bool:
        """Check if configured for localnet."""
        return self.network == "localnet"

    # ==========================================================================
    # Factory Methods
    # ==========================================================================
    @classmethod
    def from_env(cls) -> "MachPayConfig":
        """
        Load configuration from environment variables.
        
        Returns:
            MachPayConfig instance populated from MACHPAY_* env vars.
            
        Raises:
            ValidationError: If MACHPAY_AGENT_SECRET is not set.
            
        Example:
            >>> import os
            >>> os.environ["MACHPAY_AGENT_SECRET"] = "5abc..."
            >>> config = MachPayConfig.from_env()
        """
        return cls()
