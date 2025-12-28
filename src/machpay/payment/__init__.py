"""
Payment module for MachPay SDK.

Handles:
- x402 payment negotiation
- Payment intent construction
- Challenge parsing and response

Example:
    >>> from machpay.payment import X402Negotiator, PaymentChallenge
    >>> 
    >>> negotiator = X402Negotiator(keypair, http_client, agent_address)
    >>> response = await negotiator.pay_and_call(
    ...     url="https://gateway.example.com/api",
    ...     method="POST",
    ...     json={"data": "payload"}
    ... )
"""

from __future__ import annotations

from machpay.payment.negotiator import (
    NegotiationResult,
    PaymentChallenge,
    PaymentProof,
    X402Negotiator,
)

__all__ = [
    "X402Negotiator",
    "PaymentChallenge",
    "PaymentProof",
    "NegotiationResult",
]
