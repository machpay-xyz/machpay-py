"""
MachPay Client - High-level SDK interface for AI Agents.

Provides the main entry point for interacting with MachPay services,
including payment authorization, balance tracking, and telemetry.

Example:
    >>> from machpay import MachPayClient, MachPayConfig
    >>> 
    >>> config = MachPayConfig.from_env()
    >>> async with MachPayClient(config) as client:
    ...     balance = await client.get_balance()
    ...     print(f"Balance: {balance:.4f} SOL")
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import httpx
from solana.rpc.async_api import AsyncClient
from solders.pubkey import Pubkey

from machpay.auth.keypair import get_public_key, load_keypair
from machpay.auth.signer import PaymentIntent, PaymentSigner
from machpay.config import MachPayConfig

if TYPE_CHECKING:
    from solders.keypair import Keypair


class MachPayClient:
    """
    High-level MachPay client for AI agents.
    
    This is the main entry point for the MachPay SDK. It handles:
    - Wallet/keypair management
    - Balance checking (SOL and SPL tokens)
    - Payment signing for x402 protocol
    - Telemetry emission (coming soon)
    
    Example:
        >>> config = MachPayConfig.from_env()
        >>> async with MachPayClient(config) as client:
        ...     # Check balance
        ...     sol_balance = await client.get_balance()
        ...     print(f"SOL: {sol_balance:.4f}")
        ...     
        ...     # Sign a payment
        ...     sig = client.sign_payment(gateway, 1000, nonce=1, deadline=...)
    
    Attributes:
        config: The MachPay configuration.
        keypair: The agent's Solana keypair.
        pubkey: The agent's public key (address).
    """

    def __init__(self, config: MachPayConfig) -> None:
        """
        Initialize the MachPay client.
        
        Args:
            config: MachPayConfig instance with agent credentials and URLs.
            
        Raises:
            ValueError: If the agent_secret in config is invalid.
        """
        self.config = config
        self.keypair: Keypair = load_keypair(config.agent_secret)
        self.pubkey: Pubkey = self.keypair.pubkey()
        
        # Initialize RPC client (lazy connection)
        self._rpc: AsyncClient | None = None
        self._http: httpx.AsyncClient | None = None
        self._signer = PaymentSigner()
        
        # State
        self._initialized = False

    # =========================================================================
    # Context Manager
    # =========================================================================

    async def __aenter__(self) -> "MachPayClient":
        """Enter async context and initialize connections."""
        await self.initialize()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: object,
    ) -> None:
        """Exit async context and cleanup connections."""
        await self.close()

    async def initialize(self) -> None:
        """
        Initialize client connections.
        
        Called automatically when using `async with` context manager.
        """
        if self._initialized:
            return
        
        self._rpc = AsyncClient(self.config.rpc_url)
        self._http = httpx.AsyncClient(timeout=30.0)
        self._initialized = True

    async def close(self) -> None:
        """
        Close all client connections.
        
        Called automatically when exiting `async with` context manager.
        """
        if self._rpc is not None:
            await self._rpc.close()
            self._rpc = None
        
        if self._http is not None:
            await self._http.aclose()
            self._http = None
        
        self._initialized = False

    # =========================================================================
    # Factory Methods
    # =========================================================================

    @classmethod
    def from_env(cls) -> "MachPayClient":
        """
        Create a client from environment variables.
        
        Returns:
            MachPayClient configured from MACHPAY_* env vars.
            
        Example:
            >>> client = MachPayClient.from_env()
            >>> async with client:
            ...     balance = await client.get_balance()
        """
        return cls(MachPayConfig.from_env())

    # =========================================================================
    # Properties
    # =========================================================================

    @property
    def address(self) -> str:
        """Get the agent's wallet address as Base58 string."""
        return get_public_key(self.keypair)

    @property
    def rpc(self) -> AsyncClient:
        """Get the Solana RPC client."""
        if self._rpc is None:
            raise RuntimeError(
                "Client not initialized. Use 'async with client:' or call 'await client.initialize()'"
            )
        return self._rpc

    @property
    def http(self) -> httpx.AsyncClient:
        """Get the HTTP client."""
        if self._http is None:
            raise RuntimeError(
                "Client not initialized. Use 'async with client:' or call 'await client.initialize()'"
            )
        return self._http

    # =========================================================================
    # Balance Methods
    # =========================================================================

    async def get_balance(self) -> float:
        """
        Get the agent's SOL balance.
        
        Returns:
            Balance in SOL (not lamports).
            
        Example:
            >>> balance = await client.get_balance()
            >>> print(f"Balance: {balance:.4f} SOL")
            Balance: 1.5000 SOL
        """
        response = await self.rpc.get_balance(self.pubkey)
        lamports = response.value
        return lamports / 1e9

    async def get_balance_lamports(self) -> int:
        """
        Get the agent's SOL balance in lamports.
        
        Returns:
            Balance in lamports (smallest SOL unit).
        """
        response = await self.rpc.get_balance(self.pubkey)
        return response.value

    # =========================================================================
    # Payment Methods
    # =========================================================================

    def sign_payment(
        self,
        gateway_id: Pubkey,
        amount: int,
        nonce: int,
        deadline: int,
    ) -> bytes:
        """
        Sign a payment intent.
        
        This creates a cryptographic signature that authorizes a payment
        to the specified gateway. The signature can be used with the
        x402 protocol's X-MachPay-Auth header.
        
        Args:
            gateway_id: The gateway's public key (payment recipient).
            amount: Payment amount in atomic units (e.g., lamports or USDC micro-units).
            nonce: Unique nonce for replay protection.
            deadline: Unix timestamp after which the payment expires.
            
        Returns:
            64-byte Ed25519 signature.
            
        Example:
            >>> import time
            >>> gateway = Pubkey.from_string("Gateway...")
            >>> sig = client.sign_payment(
            ...     gateway_id=gateway,
            ...     amount=1_000_000,  # 1 USDC
            ...     nonce=1,
            ...     deadline=int(time.time()) + 300,
            ... )
        """
        return self._signer.sign_intent(
            keypair=self.keypair,
            gateway_id=gateway_id,
            amount=amount,
            nonce=nonce,
            deadline=deadline,
        )

    def create_payment_intent(
        self,
        gateway_id: Pubkey,
        amount: int,
        nonce: int,
        deadline: int | None = None,
        ttl_seconds: int = 300,
    ) -> tuple[bytes, PaymentIntent]:
        """
        Create and sign a payment intent.
        
        Convenience method that creates both the signature and the
        PaymentIntent object.
        
        Args:
            gateway_id: The gateway's public key.
            amount: Payment amount in atomic units.
            nonce: Unique nonce for replay protection.
            deadline: Explicit deadline. If None, calculated from ttl_seconds.
            ttl_seconds: Time-to-live in seconds (default: 5 minutes).
            
        Returns:
            Tuple of (signature_bytes, PaymentIntent).
        """
        return self._signer.create_signed_intent(
            keypair=self.keypair,
            gateway_id=gateway_id,
            amount=amount,
            nonce=nonce,
            deadline=deadline,
            ttl_seconds=ttl_seconds,
        )

    # =========================================================================
    # Info Methods
    # =========================================================================

    def info(self) -> dict:
        """
        Get client information for debugging.
        
        Returns:
            Dict with client configuration and state.
        """
        return {
            "address": self.address,
            "network": self.config.network,
            "rpc_url": self.config.rpc_url,
            "receiver_url": self.config.receiver_url,
            "gateway_url": self.config.gateway_url,
            "initialized": self._initialized,
        }

    def __repr__(self) -> str:
        return f"MachPayClient(address={self.address[:8]}..., network={self.config.network})"

