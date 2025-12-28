"""
x402 Payment Negotiator.

Handles the HTTP 402 Payment Required negotiation flow:
1. Send initial request to vendor gateway
2. Receive 402 with X-MachPay-Challenge header
3. Parse challenge and sign payment
4. Retry with X-MachPay-Auth header
5. Receive successful response

Example:
    >>> from machpay.payment.negotiator import X402Negotiator
    >>> negotiator = X402Negotiator(keypair, http_client)
    >>> response = await negotiator.pay_and_call(
    ...     url="https://gateway.example.com/api",
    ...     method="POST",
    ...     json={"data": "payload"}
    ... )
"""

from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import httpx
from solders.pubkey import Pubkey

from machpay.auth.signer import PaymentSigner
from machpay.exceptions import (
    DeadlineExpiredError,
    GatewayUnreachableError,
    InsufficientFundsError,
    MachPayError,
    NonceMismatchError,
    PaymentRejectedError,
    PaymentRequiredError,
)

if TYPE_CHECKING:
    from solders.keypair import Keypair


# =============================================================================
# Constants
# =============================================================================

# Header names for x402 protocol
HEADER_CHALLENGE = "X-MachPay-Challenge"
HEADER_AUTH = "X-MachPay-Auth"
HEADER_AGENT = "X-MachPay-Agent"
HEADER_NONCE = "X-MachPay-Nonce"
HEADER_DEADLINE = "X-MachPay-Deadline"
HEADER_AMOUNT = "X-MachPay-Amount"

# Maximum retry attempts for payment negotiation
MAX_NEGOTIATION_RETRIES = 3

# Default timeout for HTTP requests
DEFAULT_TIMEOUT = 30.0


# =============================================================================
# Data Classes
# =============================================================================

@dataclass
class PaymentChallenge:
    """
    Parsed x402 payment challenge from gateway.
    
    The challenge is sent in the X-MachPay-Challenge header when a gateway
    returns HTTP 402 Payment Required.
    
    Attributes:
        gateway_id: The vendor's wallet address (payment recipient).
        amount_atomic: Required payment amount in atomic units.
        token_mint: SPL token mint address (USDC).
        nonce: Unique nonce for replay protection.
        deadline: Unix timestamp when this challenge expires.
        description: Optional human-readable description.
        request_id: Optional request identifier for correlation.
    """
    gateway_id: str
    amount_atomic: int
    token_mint: str
    nonce: int
    deadline: int
    description: str = ""
    request_id: str = ""
    
    @classmethod
    def from_header(cls, header_value: str) -> "PaymentChallenge":
        """
        Parse a challenge from the X-MachPay-Challenge header.
        
        Args:
            header_value: Base64-encoded JSON challenge from header.
            
        Returns:
            Parsed PaymentChallenge object.
            
        Raises:
            PaymentRequiredError: If the challenge format is invalid.
            
        Example:
            >>> header = "eyJnYXRld2F5X2lkIjogIjd4S3AuLi4iLCAuLi59"
            >>> challenge = PaymentChallenge.from_header(header)
            >>> print(f"Amount: {challenge.amount_atomic} atomic units")
        """
        try:
            # Try base64 decoding first
            try:
                decoded = base64.b64decode(header_value)
                data = json.loads(decoded)
            except Exception:
                # Fallback: Try direct JSON parsing
                data = json.loads(header_value)
            
            return cls(
                gateway_id=data["gateway_id"],
                amount_atomic=int(data["amount_atomic"]),
                token_mint=data.get("token_mint", ""),
                nonce=int(data["nonce"]),
                deadline=int(data["deadline"]),
                description=data.get("description", ""),
                request_id=data.get("request_id", ""),
            )
        except (json.JSONDecodeError, KeyError, ValueError) as e:
            raise PaymentRequiredError(
                f"Invalid payment challenge format: {e}",
                details={"raw_header": header_value[:100]},
            ) from e
    
    @property
    def is_expired(self) -> bool:
        """Check if the challenge deadline has passed."""
        return time.time() > self.deadline
    
    @property
    def gateway_pubkey(self) -> Pubkey:
        """Get the gateway ID as a Solana Pubkey."""
        return Pubkey.from_string(self.gateway_id)
    
    @property
    def amount_usdc(self) -> float:
        """Get the amount in USDC (assuming 6 decimal places)."""
        return self.amount_atomic / 1_000_000


@dataclass
class PaymentProof:
    """
    Signed payment proof to submit with retry request.
    
    This is sent in the X-MachPay-Auth header after signing the challenge.
    
    Attributes:
        agent_id: The agent's public key.
        gateway_id: The vendor's public key.
        amount_atomic: Payment amount in atomic units.
        nonce: The nonce from the challenge.
        deadline: The deadline from the challenge.
        signature: Base58-encoded Ed25519 signature.
    """
    agent_id: str
    gateway_id: str
    amount_atomic: int
    nonce: int
    deadline: int
    signature: str
    
    def to_header(self) -> str:
        """
        Encode as X-MachPay-Auth header value.
        
        Returns:
            Base64-encoded JSON string for the header.
            
        Example:
            >>> proof = PaymentProof(...)
            >>> headers = {"X-MachPay-Auth": proof.to_header()}
        """
        data = {
            "agent_id": self.agent_id,
            "gateway_id": self.gateway_id,
            "amount_atomic": self.amount_atomic,
            "nonce": self.nonce,
            "deadline": self.deadline,
            "signature": self.signature,
        }
        json_str = json.dumps(data)
        return base64.b64encode(json_str.encode()).decode()


@dataclass
class NegotiationResult:
    """
    Result of a successful payment negotiation.
    
    Attributes:
        response: The final HTTP response from the gateway.
        challenge: The payment challenge that was signed.
        proof: The payment proof that was submitted.
        attempts: Number of negotiation attempts.
        total_time_ms: Total time spent on negotiation.
    """
    response: httpx.Response
    challenge: PaymentChallenge
    proof: PaymentProof
    attempts: int = 1
    total_time_ms: float = 0.0


# =============================================================================
# X402 Negotiator
# =============================================================================

class X402Negotiator:
    """
    Handles x402 payment negotiation with vendor gateways.
    
    The negotiator implements the x402 protocol flow:
    1. Make initial request to vendor
    2. If 402 received, parse X-MachPay-Challenge header
    3. Sign the payment intent
    4. Retry with X-MachPay-Auth header containing signature
    5. Return the final response
    
    Args:
        keypair: The agent's Ed25519 keypair for signing payments.
        http_client: Async HTTP client for making requests.
        agent_address: The agent's public key as a string.
        
    Example:
        >>> from solders.keypair import Keypair
        >>> import httpx
        >>> 
        >>> keypair = Keypair.from_base58_string("...")
        >>> async with httpx.AsyncClient() as http:
        ...     negotiator = X402Negotiator(keypair, http, keypair.pubkey())
        ...     response = await negotiator.pay_and_call(
        ...         url="https://gateway.example.com/v1/api",
        ...         method="POST",
        ...         json={"query": "hello"}
        ...     )
        ...     print(response.json())
    """
    
    def __init__(
        self,
        keypair: "Keypair",
        http_client: httpx.AsyncClient,
        agent_address: str,
    ) -> None:
        """
        Initialize the x402 negotiator.
        
        Args:
            keypair: Ed25519 keypair for signing payment intents.
            http_client: Async HTTP client for gateway requests.
            agent_address: Agent's public key (Base58 string).
        """
        self.keypair = keypair
        self.http = http_client
        self.agent_address = agent_address
        self._signer = PaymentSigner()
    
    async def pay_and_call(
        self,
        url: str,
        method: str = "GET",
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        data: bytes | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = MAX_NEGOTIATION_RETRIES,
    ) -> httpx.Response:
        """
        Make a paid API call with automatic x402 negotiation.
        
        This method handles the complete payment flow:
        1. Sends the initial request
        2. If 402 received, signs the payment challenge
        3. Retries with payment proof
        4. Returns the final response
        
        Args:
            url: The vendor gateway URL to call.
            method: HTTP method (GET, POST, PUT, DELETE, etc.).
            headers: Optional additional headers to include.
            params: Optional query parameters.
            json: Optional JSON body (for POST/PUT requests).
            data: Optional raw bytes body.
            timeout: Request timeout in seconds (default: 30).
            max_retries: Maximum payment negotiation attempts (default: 3).
            
        Returns:
            httpx.Response: The final response from the vendor gateway.
            
        Raises:
            PaymentRequiredError: If payment negotiation fails after max retries.
            PaymentRejectedError: If the gateway rejects the payment signature.
            InsufficientFundsError: If the agent lacks sufficient balance.
            DeadlineExpiredError: If the payment deadline has passed.
            GatewayUnreachableError: If the gateway cannot be reached.
            MachPayError: For other payment-related errors.
            
        Example:
            >>> response = await negotiator.pay_and_call(
            ...     url="https://llm.gateway.xyz/v1/chat",
            ...     method="POST",
            ...     json={
            ...         "model": "gpt-4",
            ...         "messages": [{"role": "user", "content": "Hello!"}]
            ...     },
            ...     timeout=60.0
            ... )
            >>> if response.status_code == 200:
            ...     result = response.json()
            ...     print(result["choices"][0]["message"]["content"])
        """
        start_time = time.time()
        
        # Build request headers
        request_headers = {
            HEADER_AGENT: self.agent_address,
            "User-Agent": "MachPay-SDK/0.1.0",
            **(headers or {}),
        }
        
        # Make initial request
        try:
            response = await self._make_request(
                url=url,
                method=method,
                headers=request_headers,
                params=params,
                json=json,
                data=data,
                timeout=timeout,
            )
        except httpx.RequestError as e:
            raise GatewayUnreachableError(
                f"Cannot reach gateway: {e}",
                details={"url": url},
            ) from e
        
        # If not 402, return immediately
        if response.status_code != 402:
            return response
        
        # Handle 402 Payment Required
        for attempt in range(max_retries):
            # Parse the challenge
            challenge = self._parse_challenge(response)
            
            # Validate challenge
            if challenge.is_expired:
                raise DeadlineExpiredError(
                    f"Payment deadline expired: {challenge.deadline}",
                    details={"deadline": challenge.deadline, "now": int(time.time())},
                )
            
            # Sign the payment
            proof = self._sign_challenge(challenge)
            
            # Add all required payment headers
            # Gateway expects raw base64 signature, not wrapped in JSON
            request_headers[HEADER_AUTH] = proof.signature  # Already base64 of raw bytes
            request_headers[HEADER_AMOUNT] = str(challenge.amount_atomic)
            request_headers[HEADER_NONCE] = str(challenge.nonce)
            request_headers[HEADER_DEADLINE] = str(challenge.deadline)
            
            try:
                response = await self._make_request(
                    url=url,
                    method=method,
                    headers=request_headers,
                    params=params,
                    json=json,
                    data=data,
                    timeout=timeout,
                )
            except httpx.RequestError as e:
                raise GatewayUnreachableError(
                    f"Gateway unreachable on retry: {e}",
                    details={"url": url, "attempt": attempt + 1},
                ) from e
            
            # Check response
            if response.status_code == 402:
                # Still requires payment - might be a new challenge
                continue
            elif response.status_code == 401:
                raise PaymentRejectedError(
                    "Gateway rejected payment signature",
                    details={
                        "status_code": 401,
                        "response": response.text[:200],
                    },
                )
            elif response.status_code == 403:
                # Check if it's an insufficient funds error
                try:
                    error_data = response.json()
                    if "insufficient" in error_data.get("error", "").lower():
                        raise InsufficientFundsError(
                            "Insufficient funds for payment",
                            required=challenge.amount_atomic,
                            available=0,
                        )
                except (json.JSONDecodeError, KeyError):
                    pass
                
                raise PaymentRejectedError(
                    "Payment authorization failed",
                    details={"status_code": 403, "response": response.text[:200]},
                )
            else:
                # Success or other status - return response
                return response
        
        # Exhausted retries
        elapsed_ms = (time.time() - start_time) * 1000
        raise PaymentRequiredError(
            f"Payment negotiation failed after {max_retries} attempts",
            details={
                "url": url,
                "attempts": max_retries,
                "elapsed_ms": elapsed_ms,
            },
        )
    
    def _parse_challenge(self, response: httpx.Response) -> PaymentChallenge:
        """
        Parse the payment challenge from a 402 response.
        
        Tries to parse the challenge from:
        1. X-MachPay-Challenge header (preferred)
        2. Response body JSON (fallback for compatibility)
        
        Args:
            response: The HTTP 402 response containing the challenge.
            
        Returns:
            Parsed PaymentChallenge object.
            
        Raises:
            PaymentRequiredError: If challenge cannot be parsed from header or body.
        """
        # Try header first (preferred x402 format)
        challenge_header = response.headers.get(HEADER_CHALLENGE)
        
        if challenge_header:
            return PaymentChallenge.from_header(challenge_header)
        
        # Fallback: Try to parse from response body
        try:
            body = response.json()
            challenge_data = body.get("challenge", body)
            
            # Map different field naming conventions
            gateway_id = (
                challenge_data.get("gateway_id") or 
                challenge_data.get("vendor") or
                challenge_data.get("vendor_id")
            )
            amount_atomic = (
                challenge_data.get("amount_atomic") or
                challenge_data.get("price") or
                challenge_data.get("amount")
            )
            nonce = challenge_data.get("nonce")
            deadline = challenge_data.get("deadline") or challenge_data.get("timestamp", 0) + 300  # default 5 min
            
            if not gateway_id or not amount_atomic:
                raise PaymentRequiredError(
                    "Challenge missing required fields (gateway_id, amount)",
                    details={"body": body},
                )
            
            # Handle nonce as string (UUID) or int
            if isinstance(nonce, str):
                # Convert UUID to numeric nonce (use hash)
                import hashlib
                nonce = int(hashlib.sha256(nonce.encode()).hexdigest()[:16], 16)
            
            return PaymentChallenge(
                gateway_id=str(gateway_id),
                amount_atomic=int(amount_atomic),
                token_mint=challenge_data.get("token_mint", ""),
                nonce=int(nonce) if nonce else int(time.time()),
                deadline=int(deadline),
                description=challenge_data.get("description", ""),
                request_id=challenge_data.get("request_id", ""),
            )
            
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            error_msg = response.text[:200] if response.text else "No response body"
            raise PaymentRequiredError(
                f"Gateway returned 402 without valid challenge: {error_msg}",
                details={"status_code": 402, "headers": dict(response.headers), "error": str(e)},
            ) from e
    
    def _sign_challenge(self, challenge: PaymentChallenge) -> PaymentProof:
        """
        Sign a payment challenge and create a proof.
        
        Args:
            challenge: The payment challenge to sign.
            
        Returns:
            PaymentProof with the signature.
        """
        # Sign the payment intent
        signature_bytes = self._signer.sign_intent(
            keypair=self.keypair,
            gateway_id=challenge.gateway_pubkey,
            amount=challenge.amount_atomic,
            nonce=challenge.nonce,
            deadline=challenge.deadline,
        )
        
        # Gateway expects raw signature bytes as base64
        # This is the X-MachPay-Auth header value
        signature_b64 = base64.b64encode(signature_bytes).decode()
        
        return PaymentProof(
            agent_id=self.agent_address,
            gateway_id=challenge.gateway_id,
            amount_atomic=challenge.amount_atomic,
            nonce=challenge.nonce,
            deadline=challenge.deadline,
            signature=signature_b64,  # Now base64 of raw bytes, not base58
        )
    
    async def _make_request(
        self,
        url: str,
        method: str,
        headers: dict[str, str],
        params: dict[str, Any] | None,
        json: dict[str, Any] | None,
        data: bytes | None,
        timeout: float,
    ) -> httpx.Response:
        """
        Make an HTTP request to the gateway.
        
        Args:
            url: Request URL.
            method: HTTP method.
            headers: Request headers.
            params: Query parameters.
            json: JSON body.
            data: Raw body data.
            timeout: Request timeout.
            
        Returns:
            HTTP response from the gateway.
        """
        return await self.http.request(
            method=method,
            url=url,
            headers=headers,
            params=params,
            json=json,
            content=data,
            timeout=timeout,
        )

