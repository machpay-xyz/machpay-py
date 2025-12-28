"""
MachPay SDK Exceptions.

All exceptions inherit from MachPayError for easy catching.

Example:
    >>> try:
    ...     await client.pay_and_call(...)
    ... except InsufficientFundsError:
    ...     print("Need to top up balance!")
    ... except MachPayError as e:
    ...     print(f"MachPay error: {e}")
"""

from __future__ import annotations


class MachPayError(Exception):
    """Base exception for all MachPay SDK errors."""

    def __init__(self, message: str, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def __str__(self) -> str:
        if self.details:
            return f"{self.message} | Details: {self.details}"
        return self.message


# =============================================================================
# Authentication Errors
# =============================================================================


class AuthenticationError(MachPayError):
    """Failed to authenticate with the gateway."""

    pass


class InvalidKeypairError(AuthenticationError):
    """Keypair is invalid or corrupted."""

    pass


class SignatureError(AuthenticationError):
    """Failed to sign or verify a signature."""

    pass


# =============================================================================
# Payment Errors
# =============================================================================


class PaymentError(MachPayError):
    """Base class for payment-related errors."""

    pass


class PaymentRequiredError(PaymentError):
    """
    Gateway requires payment (HTTP 402).
    
    This is typically handled automatically by the SDK.
    If you see this, the 402 negotiation loop may have failed.
    """

    pass


class PaymentRejectedError(PaymentError):
    """
    Gateway rejected the payment signature.
    
    Possible causes:
    - Invalid signature
    - Expired nonce
    - Incorrect amount
    """

    pass


class InsufficientFundsError(PaymentError):
    """
    Agent does not have enough balance to make this payment.
    
    Attributes:
        required: Amount required (atomic units)
        available: Amount available (atomic units)
    """

    def __init__(
        self, message: str, required: int = 0, available: int = 0
    ) -> None:
        super().__init__(message, {"required": required, "available": available})
        self.required = required
        self.available = available


class NonceMismatchError(PaymentError):
    """Nonce in response does not match the challenge."""

    pass


class DeadlineExpiredError(PaymentError):
    """Payment deadline has passed."""

    pass


# =============================================================================
# Network Errors
# =============================================================================


class NetworkError(MachPayError):
    """Network communication error."""

    pass


class GatewayUnreachableError(NetworkError):
    """Cannot reach the vendor gateway."""

    pass


class ReceiverUnreachableError(NetworkError):
    """Cannot reach the MachPay Receiver for telemetry."""

    pass


class RPCError(NetworkError):
    """Solana RPC call failed."""

    pass


# =============================================================================
# Configuration Errors
# =============================================================================


class ConfigurationError(MachPayError):
    """Invalid or missing configuration."""

    pass


class MissingSecretError(ConfigurationError):
    """Agent secret key is not configured."""

    pass


# =============================================================================
# Discovery Errors
# =============================================================================


class DiscoveryError(MachPayError):
    """Vendor discovery failed."""

    pass


class VendorNotFoundError(DiscoveryError):
    """Vendor with the given service_id was not found."""

    pass


