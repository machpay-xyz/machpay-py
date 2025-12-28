"""
Payment module for MachPay SDK.

Handles:
- x402 payment negotiation
- Payment intent construction
- Challenge parsing and response

Example:
    >>> from machpay.payment import X402Negotiator
    >>> negotiator = X402Negotiator(keypair, http_client)
    >>> response = await negotiator.authorize_request(url, method="POST", json={...})
"""

from __future__ import annotations

# Will be implemented in Phase 2
# from machpay.payment.x402 import X402Negotiator
# from machpay.payment.intent import PaymentIntent
# from machpay.payment.challenge import PaymentChallenge

__all__ = [
    # "X402Negotiator",
    # "PaymentIntent",
    # "PaymentChallenge",
]


