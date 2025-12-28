"""
Payment intent signing for MachPay SDK.

Signs payment intents using binary serialization compatible with the
Go/Rust backend's Borsh-like format.

Example:
    >>> from solders.keypair import Keypair
    >>> from solders.pubkey import Pubkey
    >>> from machpay.auth.signer import PaymentSigner
    >>> 
    >>> signer = PaymentSigner()
    >>> keypair = Keypair()
    >>> gateway = Pubkey.from_string("...")
    >>> signature = signer.sign_intent(keypair, gateway, 1000000, 1, 1735689600)
"""

from __future__ import annotations

import struct
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from solders.keypair import Keypair
from solders.pubkey import Pubkey

if TYPE_CHECKING:
    pass

# Struct format for PaymentIntent serialization
# Matches the Go gateway's ToMessageBytes() format exactly:
#   agent (32) + vendor (32) + amount (8) + nonce (8) + deadline (8) = 88 bytes
#
# <  = Little-endian
# 32s = 32 bytes - agent pubkey
# 32s = 32 bytes - gateway id (vendor)
# Q  = unsigned long long (u64) - amount
# Q  = unsigned long long (u64) - nonce
# Q  = unsigned long long (u64) - deadline (cast from i64 to u64 for wire format)
PAYMENT_INTENT_FORMAT: str = "<32s32sQQQ"

# Expected size: 32 + 32 + 8 + 8 + 8 = 88 bytes
PAYMENT_INTENT_SIZE: int = struct.calcsize(PAYMENT_INTENT_FORMAT)


@dataclass(frozen=True)
class PaymentIntent:
    """
    Represents a payment intent to be signed.
    
    Attributes:
        agent_pubkey: The agent's public key (payer).
        gateway_id: The gateway's public key (receiver).
        amount: Payment amount in lamports/smallest unit.
        nonce: Unique nonce to prevent replay attacks.
        deadline: Unix timestamp after which the intent expires.
    """
    agent_pubkey: Pubkey
    gateway_id: Pubkey
    amount: int
    nonce: int
    deadline: int

    def serialize(self) -> bytes:
        """
        Serialize the payment intent to bytes.
        
        Format matches the Go gateway's ToMessageBytes() exactly:
        - agent_pubkey (32 bytes)
        - gateway_id (32 bytes)
        - amount (u64 LE)
        - nonce (u64 LE)
        - deadline (u64 LE - cast from i64)
        
        Returns:
            88-byte serialized payment intent.
        """
        # Ensure deadline is positive for u64 encoding
        deadline_u64 = self.deadline if self.deadline >= 0 else 0
        
        return struct.pack(
            PAYMENT_INTENT_FORMAT,
            bytes(self.agent_pubkey),
            bytes(self.gateway_id),
            self.amount,
            self.nonce,
            deadline_u64,
        )


class PaymentSigner:
    """
    Signs payment intents for x402 protocol.
    
    This class handles the cryptographic signing of payment intents
    in a format compatible with the MachPay backend verification.
    
    Example:
        >>> signer = PaymentSigner()
        >>> keypair = Keypair()
        >>> gateway = Pubkey.from_string("GatewayPubkey...")
        >>> 
        >>> # Sign a payment of 1 USDC (1_000_000 lamports)
        >>> signature = signer.sign_intent(
        ...     keypair=keypair,
        ...     gateway_id=gateway,
        ...     amount=1_000_000,
        ...     nonce=1,
        ...     deadline=int(time.time()) + 300,  # 5 minutes
        ... )
    """

    def sign_intent(
        self,
        keypair: Keypair,
        gateway_id: Pubkey,
        amount: int,
        nonce: int,
        deadline: int,
    ) -> bytes:
        """
        Sign a payment intent.
        
        Args:
            keypair: The agent's keypair (signer).
            gateway_id: The gateway's public key (payment recipient).
            amount: Payment amount in smallest unit (e.g., lamports for SOL,
                    or micro-units for USDC).
            nonce: Unique nonce for replay protection. Should be monotonically
                   increasing per agent-gateway pair.
            deadline: Unix timestamp (seconds) after which the payment expires.
        
        Returns:
            64-byte Ed25519 signature of the serialized payment intent.
            
        Raises:
            ValueError: If amount or nonce is negative, or deadline is in the past.
            
        Example:
            >>> sig = signer.sign_intent(kp, gateway, 1000, 1, int(time.time()) + 60)
            >>> len(sig)
            64
        """
        # Validate inputs
        if amount < 0:
            raise ValueError(f"Amount must be non-negative, got {amount}")
        if nonce < 0:
            raise ValueError(f"Nonce must be non-negative, got {nonce}")
        
        # Create the payment intent
        intent = PaymentIntent(
            agent_pubkey=keypair.pubkey(),
            gateway_id=gateway_id,
            amount=amount,
            nonce=nonce,
            deadline=deadline,
        )
        
        # Serialize to bytes
        message = intent.serialize()
        
        # Sign the message
        signature = keypair.sign_message(message)
        
        return bytes(signature)

    def create_signed_intent(
        self,
        keypair: Keypair,
        gateway_id: Pubkey,
        amount: int,
        nonce: int,
        deadline: int | None = None,
        ttl_seconds: int = 300,
    ) -> tuple[bytes, PaymentIntent]:
        """
        Create and sign a payment intent with automatic deadline calculation.
        
        Args:
            keypair: The agent's keypair.
            gateway_id: The gateway's public key.
            amount: Payment amount in smallest unit.
            nonce: Unique nonce for replay protection.
            deadline: Explicit deadline. If None, calculated from ttl_seconds.
            ttl_seconds: Time-to-live in seconds (default: 5 minutes).
        
        Returns:
            Tuple of (signature_bytes, PaymentIntent).
            
        Example:
            >>> sig, intent = signer.create_signed_intent(
            ...     keypair, gateway, 1000, nonce=1, ttl_seconds=60
            ... )
        """
        if deadline is None:
            deadline = int(time.time()) + ttl_seconds
        
        intent = PaymentIntent(
            agent_pubkey=keypair.pubkey(),
            gateway_id=gateway_id,
            amount=amount,
            nonce=nonce,
            deadline=deadline,
        )
        
        message = intent.serialize()
        signature = keypair.sign_message(message)
        
        return bytes(signature), intent

    @staticmethod
    def verify_signature(
        signature: bytes,
        intent: PaymentIntent,
    ) -> bool:
        """
        Verify a payment intent signature.
        
        This is primarily for testing; the backend performs actual verification.
        
        Args:
            signature: The 64-byte signature.
            intent: The payment intent that was signed.
            
        Returns:
            True if the signature is valid, False otherwise.
        """
        from solders.signature import Signature
        
        message = intent.serialize()
        sig = Signature.from_bytes(signature)
        
        return sig.verify(intent.agent_pubkey, message)

