"""
MachPay Authentication Module.

Provides keypair management, identity utilities, and payment signing for AI agents.
"""

from machpay.auth.keypair import (
    get_public_key,
    keypair_to_base58,
    load_keypair,
)
from machpay.auth.signer import (
    PaymentIntent,
    PaymentSigner,
)

__all__ = [
    # Keypair management
    "load_keypair",
    "keypair_to_base58",
    "get_public_key",
    # Payment signing
    "PaymentIntent",
    "PaymentSigner",
]
