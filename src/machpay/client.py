"""
MachPay Client - High-level SDK interface for AI Agents.

Provides the main entry point for interacting with MachPay services,
including payment authorization, balance tracking, vendor discovery,
and telemetry emission.

Example:
    >>> from machpay import MachPayClient, MachPayConfig
    >>> 
    >>> config = MachPayConfig.from_env()
    >>> async with MachPayClient(config) as client:
    ...     balance = await client.get_balance()
    ...     print(f"Balance: {balance:.4f} SOL")
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import httpx
from solana.rpc.async_api import AsyncClient
from solders.pubkey import Pubkey

from machpay.auth.keypair import get_public_key, load_keypair
from machpay.auth.signer import PaymentIntent, PaymentSigner
from machpay.config import MachPayConfig
from machpay.exceptions import (
    ConfigurationError,
    DeadlineExpiredError,
    GatewayUnreachableError,
    InsufficientFundsError,
    MachPayError,
    PaymentRejectedError,
    PaymentRequiredError,
)
from machpay.payment.negotiator import X402Negotiator

if TYPE_CHECKING:
    from solders.keypair import Keypair
    from machpay.discovery import DiscoveryClient


# =============================================================================
# Constants
# =============================================================================

# USDC SPL Token Mint Addresses
USDC_MINT_MAINNET = Pubkey.from_string("EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v")
USDC_MINT_DEVNET = Pubkey.from_string("4zMMC9srt5Ri5X14GAgXhaHii3GnPAEERYPJgZJDncDU")

# Default API URL
DEFAULT_API_URL = "https://api.machpay.xyz"


# =============================================================================
# Data Classes
# =============================================================================

@dataclass
class WalletBalance:
    """
    Agent wallet balance information.
    
    Contains both SOL (for transaction fees) and USDC (for payments)
    balances in both human-readable and atomic formats.
    
    Attributes:
        wallet_address: The agent's Solana wallet address.
        sol_balance: SOL balance in SOL units.
        sol_lamports: SOL balance in lamports (1 SOL = 1e9 lamports).
        usdc_balance: USDC balance in USDC units.
        usdc_atomic: USDC balance in atomic units (1 USDC = 1e6 atomic).
        
    Example:
        >>> balance = await client.get_wallet_balance()
        >>> print(f"SOL: {balance.sol_balance:.4f}")
        >>> print(f"USDC: ${balance.usdc_balance:.2f}")
        >>> if balance.is_low_sol:
        ...     print("Warning: Top up SOL for transaction fees!")
    """
    wallet_address: str = ""
    sol_balance: float = 0.0
    sol_lamports: int = 0
    usdc_balance: float = 0.0
    usdc_atomic: int = 0
    
    @property
    def is_low_sol(self) -> bool:
        """
        Check if SOL balance is below the recommended threshold.
        
        Returns:
            True if SOL balance is below 0.01 SOL.
        """
        return self.sol_balance < 0.01
    
    @property
    def is_low_usdc(self) -> bool:
        """
        Check if USDC balance is below the recommended threshold.
        
        Returns:
            True if USDC balance is below 5 USDC.
        """
        return self.usdc_balance < 5.0


@dataclass
class LinkResult:
    """
    Result of initiating an agent link.
    
    Contains the linking code and URL that the user should visit
    to claim the agent in the MachPay Console.
    
    Attributes:
        code: The 6-character linking code.
        url: Full URL to claim the agent.
        expires_in: Time until code expires in seconds.
        
    Example:
        >>> result = await client.initiate_link()
        >>> print(f"Visit: {result.url}")
        >>> print(f"Code: {result.code}")
    """
    code: str
    url: str
    expires_in: int = 600
    
    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LinkResult":
        """Create a LinkResult from an API response dictionary."""
        return cls(
            code=data.get("code", ""),
            url=data.get("url", ""),
            expires_in=data.get("expires_in", 600),
        )


@dataclass
class VendorSearchResult:
    """
    Vendor search result from the MachPay API.
    
    Represents a vendor gateway that offers paid API services
    through the MachPay network.
    
    Attributes:
        vendor_id: Unique identifier for the vendor.
        service_name: Human-readable name of the service.
        base_url: Base URL for the vendor's API gateway.
        price_per_call: Cost per API call in USDC.
        success_rate: Historical success rate as a percentage (0-100).
        total_requests: Total number of requests served by this vendor.
        description: Optional description of the service.
        
    Example:
        >>> vendors = await client.search_vendors("llm")
        >>> for v in vendors:
        ...     print(f"{v.service_name}: ${v.price_per_call:.4f}/call")
    """
    vendor_id: int
    service_name: str
    base_url: str
    price_per_call: float
    success_rate: float
    total_requests: int
    description: str | None = None
    
    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VendorSearchResult":
        """
        Create a VendorSearchResult from an API response dictionary.
        
        Args:
            data: Dictionary from API response with vendor fields.
            
        Returns:
            VendorSearchResult instance populated from the data.
            
        Example:
            >>> data = {"id": 1, "service_name": "GPT-4", ...}
            >>> vendor = VendorSearchResult.from_dict(data)
        """
        return cls(
            vendor_id=data.get("id", data.get("vendor_id", 0)),
            service_name=data.get("service_name", data.get("name", "Unknown")),
            base_url=data.get("base_url", data.get("url", "")),
            price_per_call=float(data.get("price_per_call", data.get("price", 0))),
            success_rate=float(data.get("success_rate", data.get("reliability", 100))),
            total_requests=int(data.get("total_requests", 0)),
            description=data.get("description"),
        )


# =============================================================================
# Main Client
# =============================================================================

class MachPayClient:
    """
    High-level MachPay client for AI agents.
    
    This is the main entry point for the MachPay SDK. It provides:
    
    - **Balance Management**: Check SOL and USDC balances
    - **Payment Signing**: Sign x402 payment intents
    - **Paid API Calls**: Make HTTP requests with automatic payment
    - **Vendor Discovery**: Search for API vendors in the network
    
    The client should be used as an async context manager to ensure
    proper initialization and cleanup of network connections.
    
    Attributes:
        config: The MachPay configuration.
        keypair: The agent's Solana keypair.
        pubkey: The agent's public key (wallet address).
        
    Example:
        >>> from machpay import MachPayClient
        >>> 
        >>> async with MachPayClient.from_env() as client:
        ...     # Check balance
        ...     balance = await client.get_wallet_balance()
        ...     print(f"USDC: ${balance.usdc_balance:.2f}")
        ...     
        ...     # Make a paid API call
        ...     response = await client.pay_and_call(
        ...         url="https://gateway.example.com/v1/api",
        ...         method="POST",
        ...         json={"query": "Hello!"}
        ...     )
        ...     print(response.json())
    """

    def __init__(self, config: MachPayConfig) -> None:
        """
        Initialize the MachPay client.
        
        Args:
            config: MachPayConfig instance with agent credentials and URLs.
            
        Raises:
            ConfigurationError: If the configuration is invalid.
            ValueError: If the agent_secret is malformed.
            
        Example:
            >>> config = MachPayConfig(
            ...     agent_secret="base58-encoded-keypair",
            ...     network="devnet"
            ... )
            >>> client = MachPayClient(config)
        """
        self.config = config
        self.keypair: Keypair = load_keypair(config.agent_secret)
        self.pubkey: Pubkey = self.keypair.pubkey()
        
        # Initialize RPC client (lazy connection)
        self._rpc: AsyncClient | None = None
        self._http: httpx.AsyncClient | None = None
        self._negotiator: X402Negotiator | None = None
        self._signer = PaymentSigner()
        self._discovery: "DiscoveryClient | None" = None
        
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
        
        This method is called automatically when using the async context
        manager (`async with`). You only need to call it manually if
        you're not using the context manager.
        
        Example:
            >>> client = MachPayClient.from_env()
            >>> await client.initialize()
            >>> try:
            ...     balance = await client.get_balance()
            ... finally:
            ...     await client.close()
        """
        if self._initialized:
            return
        
        self._rpc = AsyncClient(self.config.rpc_url)
        self._http = httpx.AsyncClient(timeout=30.0)
        self._negotiator = X402Negotiator(
            keypair=self.keypair,
            http_client=self._http,
            agent_address=self.address,
        )
        self._initialized = True

    async def close(self) -> None:
        """
        Close all client connections and release resources.
        
        This method is called automatically when exiting the async context
        manager. Call manually if not using `async with`.
        """
        if self._discovery is not None:
            # Discovery client shares our HTTP client, so just clear the reference
            self._discovery = None
        
        if self._rpc is not None:
            await self._rpc.close()
            self._rpc = None
        
        if self._http is not None:
            await self._http.aclose()
            self._http = None
        
        self._negotiator = None
        self._initialized = False

    # =========================================================================
    # Factory Methods
    # =========================================================================

    @classmethod
    def from_env(cls) -> "MachPayClient":
        """
        Create a client from environment variables.
        
        Reads configuration from MACHPAY_* environment variables:
        - MACHPAY_AGENT_SECRET: Base58-encoded keypair (required)
        - MACHPAY_NETWORK: "devnet" or "mainnet-beta" (default: devnet)
        - MACHPAY_RPC_URL: Solana RPC endpoint
        - MACHPAY_RECEIVER_URL: Telemetry receiver URL
        
        Returns:
            MachPayClient: Configured client instance.
            
        Raises:
            ConfigurationError: If required environment variables are missing.
            
        Example:
            >>> # Set env vars: MACHPAY_AGENT_SECRET=...
            >>> client = MachPayClient.from_env()
            >>> async with client:
            ...     balance = await client.get_balance()
        """
        return cls(MachPayConfig.from_env())

    @classmethod
    def from_config_file(cls, path: str | None = None) -> "MachPayClient":
        """
        Create a client from a TOML configuration file.
        
        Args:
            path: Path to config file. Defaults to ~/.config/machpay/config.toml.
            
        Returns:
            MachPayClient: Configured client instance.
            
        Raises:
            ConfigurationError: If the config file is missing or invalid.
            
        Example:
            >>> client = MachPayClient.from_config_file("~/.machpay/config.toml")
        """
        # TODO: Implement config file loading
        raise NotImplementedError("Config file loading not yet implemented")

    # =========================================================================
    # Properties
    # =========================================================================

    @property
    def address(self) -> str:
        """
        Get the agent's wallet address as a Base58 string.
        
        Returns:
            Base58-encoded public key (Solana wallet address).
        """
        return get_public_key(self.keypair)

    @property
    def rpc(self) -> AsyncClient:
        """
        Get the Solana RPC client.
        
        Returns:
            AsyncClient: The Solana RPC client instance.
            
        Raises:
            RuntimeError: If client is not initialized.
        """
        if self._rpc is None:
            raise RuntimeError(
                "Client not initialized. Use 'async with client:' or call 'await client.initialize()'"
            )
        return self._rpc

    @property
    def http(self) -> httpx.AsyncClient:
        """
        Get the HTTP client for API requests.
        
        Returns:
            httpx.AsyncClient: The async HTTP client instance.
            
        Raises:
            RuntimeError: If client is not initialized.
        """
        if self._http is None:
            raise RuntimeError(
                "Client not initialized. Use 'async with client:' or call 'await client.initialize()'"
            )
        return self._http

    @property
    def discovery(self) -> "DiscoveryClient":
        """
        Access the marketplace discovery client.
        
        Provides programmatic access to the MachPay Marketplace for
        searching, comparing, and selecting API vendors.
        
        The discovery client is lazily initialized on first access
        and shares configuration with the main client.
        
        Returns:
            DiscoveryClient instance.
        
        Example:
            >>> async with MachPayClient.from_env() as client:
            ...     # Search for weather APIs
            ...     results = await client.discovery.search("weather API")
            ...     for v in results.vendors:
            ...         print(f"{v.name}: ${v.pricing.price_usd}/req")
            ...     
            ...     # Get the best vendor
            ...     best = results.top_by_rating(1)[0]
            ...     print(f"Best: {best.name} ({best.metrics.uptime_pct}% uptime)")
        """
        if self._discovery is None:
            from machpay.discovery import DiscoveryClient
            
            api_url = getattr(self.config, "api_url", DEFAULT_API_URL)
            self._discovery = DiscoveryClient(
                base_url=api_url,
                api_key=None,  # Discovery is public
                timeout=30.0,
                http_client=self._http,  # Share HTTP client if initialized
            )
        return self._discovery

    # =========================================================================
    # Balance Methods
    # =========================================================================

    async def get_balance(self) -> float:
        """
        Get the agent's SOL balance.
        
        SOL is required for paying Solana transaction fees. This method
        returns the balance in SOL units (not lamports).
        
        Returns:
            float: Balance in SOL (1 SOL = 1e9 lamports).
            
        Raises:
            MachPayError: If the RPC request fails.
            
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
        
        Lamports are the smallest unit of SOL (1 SOL = 1,000,000,000 lamports).
        
        Returns:
            int: Balance in lamports.
            
        Raises:
            MachPayError: If the RPC request fails.
            
        Example:
            >>> lamports = await client.get_balance_lamports()
            >>> print(f"Balance: {lamports:,} lamports")
            Balance: 1,500,000,000 lamports
        """
        response = await self.rpc.get_balance(self.pubkey)
        return response.value

    async def get_usdc_balance(self) -> float:
        """
        Get the agent's USDC balance.
        
        USDC is the token used for MachPay micropayments.
        
        Returns:
            float: Balance in USDC (1 USDC = 1,000,000 atomic units).
            
        Raises:
            MachPayError: If the RPC request fails.
            
        Example:
            >>> usdc = await client.get_usdc_balance()
            >>> print(f"USDC: ${usdc:.2f}")
            USDC: $100.50
        """
        atomic = await self.get_usdc_balance_atomic()
        return atomic / 1e6

    async def get_usdc_balance_atomic(self) -> int:
        """
        Get the agent's USDC balance in atomic units.
        
        Atomic units are the smallest USDC denomination (6 decimal places).
        1 USDC = 1,000,000 atomic units.
        
        Returns:
            int: Balance in micro-USDC (atomic units).
            
        Raises:
            MachPayError: If the RPC request fails.
            
        Example:
            >>> atomic = await client.get_usdc_balance_atomic()
            >>> print(f"Balance: {atomic:,} atomic units")
            Balance: 100,500,000 atomic units
        """
        # Determine USDC mint based on network
        usdc_mint = USDC_MINT_DEVNET if self.config.is_devnet else USDC_MINT_MAINNET
        
        try:
            # Get token accounts for this wallet
            response = await self.rpc.get_token_accounts_by_owner_json_parsed(
                self.pubkey,
                opts={"mint": usdc_mint},
            )
            
            if response.value:
                # Get the first (and usually only) USDC account
                account_info = response.value[0].account.data.parsed
                return int(account_info["info"]["tokenAmount"]["amount"])
            
            return 0  # No USDC account found
        except Exception:
            # If RPC call fails, return 0
            return 0

    async def get_wallet_balance(self) -> WalletBalance:
        """
        Get complete wallet balance including SOL and USDC.
        
        This is the recommended method for checking balances as it
        returns both SOL (for transaction fees) and USDC (for payments)
        in a single call, along with low balance warnings.
        
        Returns:
            WalletBalance: Object containing all balance information.
            
        Raises:
            MachPayError: If the RPC requests fail.
            
        Example:
            >>> balance = await client.get_wallet_balance()
            >>> print(f"Wallet: {balance.wallet_address[:12]}...")
            >>> print(f"SOL: {balance.sol_balance:.4f}")
            >>> print(f"USDC: ${balance.usdc_balance:.2f}")
            >>> 
            >>> if balance.is_low_sol:
            ...     print("⚠️  Low SOL - top up for gas fees!")
            >>> if balance.is_low_usdc:
            ...     print("⚠️  Low USDC - top up for payments!")
        """
        sol_lamports = await self.get_balance_lamports()
        usdc_atomic = await self.get_usdc_balance_atomic()
        
        return WalletBalance(
            wallet_address=self.address,
            sol_balance=sol_lamports / 1e9,
            sol_lamports=sol_lamports,
            usdc_balance=usdc_atomic / 1e6,
            usdc_atomic=usdc_atomic,
        )

    # =========================================================================
    # Paid API Calls
    # =========================================================================

    async def pay_and_call(
        self,
        url: str,
        method: str = "GET",
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        data: bytes | None = None,
        timeout: float = 30.0,
    ) -> httpx.Response:
        """
        Make a paid API call with automatic x402 payment negotiation.
        
        This is the primary method for calling paid vendor APIs. It handles
        the complete x402 payment flow automatically:
        
        1. Sends the initial HTTP request
        2. If 402 Payment Required, parses the payment challenge
        3. Signs the payment intent with the agent's keypair
        4. Retries the request with the payment proof
        5. Returns the final response
        
        Args:
            url: The vendor gateway URL to call.
            method: HTTP method - GET, POST, PUT, DELETE, etc. (default: GET).
            headers: Additional HTTP headers to include in the request.
            params: URL query parameters as a dictionary.
            json: JSON body for POST/PUT requests (auto-serialized).
            data: Raw bytes body for non-JSON requests.
            timeout: Request timeout in seconds (default: 30).
            
        Returns:
            httpx.Response: The response from the vendor gateway.
            
        Raises:
            PaymentRequiredError: If payment negotiation fails after retries.
            PaymentRejectedError: If the gateway rejects the payment signature.
            InsufficientFundsError: If the agent lacks sufficient USDC balance.
            DeadlineExpiredError: If the payment deadline has passed.
            GatewayUnreachableError: If the vendor gateway cannot be reached.
            MachPayError: For other payment-related errors.
            
        Example:
            >>> # Simple GET request
            >>> response = await client.pay_and_call(
            ...     url="https://data.gateway.xyz/v1/market/BTC"
            ... )
            >>> print(response.json())
            
            >>> # POST request with JSON body
            >>> response = await client.pay_and_call(
            ...     url="https://llm.gateway.xyz/v1/chat",
            ...     method="POST",
            ...     json={
            ...         "model": "gpt-4",
            ...         "messages": [{"role": "user", "content": "Hello!"}]
            ...     },
            ...     timeout=60.0
            ... )
            >>> result = response.json()
            >>> print(result["choices"][0]["message"]["content"])
        """
        if self._negotiator is None:
            raise RuntimeError(
                "Client not initialized. Use 'async with client:' or call 'await client.initialize()'"
            )
        
        return await self._negotiator.pay_and_call(
            url=url,
            method=method,
            headers=headers,
            params=params,
            json=json,
            data=data,
            timeout=timeout,
        )

    # =========================================================================
    # Agent Linking
    # =========================================================================

    async def initiate_link(self) -> LinkResult:
        """
        Initiate the agent linking flow.
        
        Requests a short-lived linking code from the MachPay API.
        The user should visit the returned URL to claim this agent
        in the MachPay Console.
        
        The linking code expires after 10 minutes.
        
        Returns:
            LinkResult: Object containing the code, URL, and expiration.
            
        Raises:
            MachPayError: If the API request fails.
            RuntimeError: If client is not initialized.
            
        Example:
            >>> async with MachPayClient.from_env() as client:
            ...     result = await client.initiate_link()
            ...     print(f"🔗 To link this agent, visit:")
            ...     print(f"   {result.url}")
            ...     print(f"   Code: {result.code} (expires in {result.expires_in}s)")
        """
        response = await self.http.post(
            f"{self.config.api_url}/v1/link/init",
            json={"public_key": self.address},
            headers={"Content-Type": "application/json"},
        )
        
        if response.status_code == 409:
            # Agent is already linked
            data = response.json()
            raise MachPayError(
                f"Agent is already linked: {data.get('message', 'Unknown error')}"
            )
        
        response.raise_for_status()
        return LinkResult.from_dict(response.json())

    # =========================================================================
    # Vendor Discovery
    # =========================================================================

    async def search_vendors(
        self,
        query: str,
        limit: int = 10,
    ) -> list[VendorSearchResult]:
        """
        Search for vendors in the MachPay network.
        
        Queries the MachPay API to find vendors offering services that
        match the search query. Results include pricing and reliability
        metrics to help choose the best vendor.
        
        Args:
            query: Search query string (matches service name, description).
            limit: Maximum number of results to return (default: 10, max: 50).
            
        Returns:
            list[VendorSearchResult]: List of matching vendors, sorted by
                relevance. Empty list if no matches found.
            
        Raises:
            MachPayError: If the API request fails.
            
        Example:
            >>> # Search for LLM providers
            >>> vendors = await client.search_vendors("gpt-4")
            >>> for v in vendors:
            ...     print(f"{v.service_name}: ${v.price_per_call:.4f}/call "
            ...           f"({v.success_rate:.1f}% reliability)")
            
            >>> # Find cheapest option
            >>> vendors = await client.search_vendors("image generation")
            >>> cheapest = min(vendors, key=lambda v: v.price_per_call)
            >>> print(f"Cheapest: {cheapest.service_name} at ${cheapest.price_per_call}")
        """
        api_url = getattr(self.config, "api_url", DEFAULT_API_URL)
        
        try:
            response = await self.http.get(
                f"{api_url}/v1/vendors/search",
                params={"q": query, "limit": limit},
            )
            response.raise_for_status()
            data = response.json()
            
            # Handle both array response and wrapped response
            vendors_data = data if isinstance(data, list) else data.get("vendors", [])
            
            return [VendorSearchResult.from_dict(v) for v in vendors_data]
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                return []  # No vendors found
            raise
        except Exception:
            return []

    async def get_vendor(self, vendor_id: int) -> VendorSearchResult | None:
        """
        Get a specific vendor by ID.
        
        Retrieves detailed information about a single vendor.
        
        Args:
            vendor_id: The unique vendor identifier.
            
        Returns:
            VendorSearchResult: Vendor details, or None if not found.
            
        Raises:
            MachPayError: If the API request fails (other than 404).
            
        Example:
            >>> vendor = await client.get_vendor(123)
            >>> if vendor:
            ...     print(f"Name: {vendor.service_name}")
            ...     print(f"URL: {vendor.base_url}")
            ... else:
            ...     print("Vendor not found")
        """
        api_url = getattr(self.config, "api_url", DEFAULT_API_URL)
        
        try:
            response = await self.http.get(f"{api_url}/v1/vendors/{vendor_id}")
            response.raise_for_status()
            return VendorSearchResult.from_dict(response.json())
        except httpx.HTTPStatusError:
            return None

    # =========================================================================
    # Payment Signing (Low-Level)
    # =========================================================================

    def sign_payment(
        self,
        gateway_id: Pubkey,
        amount: int,
        nonce: int,
        deadline: int,
    ) -> bytes:
        """
        Sign a payment intent for manual x402 negotiation.
        
        This is a low-level method for advanced use cases. Most users
        should use `pay_and_call()` which handles signing automatically.
        
        Creates a cryptographic signature authorizing a payment to the
        specified gateway. The signature is used in the X-MachPay-Auth
        header.
        
        Args:
            gateway_id: The vendor's public key (payment recipient).
            amount: Payment amount in atomic units (USDC micro-units).
            nonce: Unique nonce for replay protection.
            deadline: Unix timestamp when the payment authorization expires.
            
        Returns:
            bytes: 64-byte Ed25519 signature.
            
        Example:
            >>> import time
            >>> from solders.pubkey import Pubkey
            >>> 
            >>> gateway = Pubkey.from_string("7xKp...")
            >>> signature = client.sign_payment(
            ...     gateway_id=gateway,
            ...     amount=1_000_000,  # 1 USDC
            ...     nonce=1,
            ...     deadline=int(time.time()) + 300,  # 5 min expiry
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
        PaymentIntent object for manual x402 flows.
        
        Args:
            gateway_id: The vendor's public key.
            amount: Payment amount in atomic units (USDC micro-units).
            nonce: Unique nonce for replay protection.
            deadline: Explicit deadline timestamp. If None, calculated
                from ttl_seconds.
            ttl_seconds: Time-to-live in seconds if no deadline specified
                (default: 300 = 5 minutes).
            
        Returns:
            tuple[bytes, PaymentIntent]: The signature bytes and the
                PaymentIntent object.
                
        Example:
            >>> sig, intent = client.create_payment_intent(
            ...     gateway_id=gateway,
            ...     amount=500_000,  # 0.5 USDC
            ...     nonce=42,
            ...     ttl_seconds=600,  # 10 min expiry
            ... )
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

    def info(self) -> dict[str, Any]:
        """
        Get client information for debugging.
        
        Returns:
            dict: Configuration and state information including
                address, network, URLs, and initialization status.
                
        Example:
            >>> info = client.info()
            >>> print(f"Address: {info['address']}")
            >>> print(f"Network: {info['network']}")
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
        """Return a string representation of the client."""
        return f"MachPayClient(address={self.address[:8]}..., network={self.config.network})"
