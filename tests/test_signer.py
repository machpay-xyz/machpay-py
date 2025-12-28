"""Tests for payment intent signing."""

import struct
import time

import pytest
from solders.keypair import Keypair
from solders.pubkey import Pubkey

from machpay.auth.signer import (
    PAYMENT_INTENT_DISCRIMINATOR,
    PAYMENT_INTENT_FORMAT,
    PAYMENT_INTENT_SIZE,
    PaymentIntent,
    PaymentSigner,
)


class TestPaymentIntent:
    """Test PaymentIntent serialization."""

    def test_serialize_format(self):
        """Serialization produces correct byte format."""
        agent = Keypair()
        gateway = Keypair().pubkey()
        
        intent = PaymentIntent(
            agent_pubkey=agent.pubkey(),
            gateway_id=gateway,
            amount=1_000_000,
            nonce=42,
            deadline=1735689600,
        )
        
        data = intent.serialize()
        
        # Check size
        assert len(data) == PAYMENT_INTENT_SIZE
        assert len(data) == 89  # 1 + 32 + 32 + 8 + 8 + 8
        
        # Unpack and verify
        discriminator, agent_bytes, gateway_bytes, amount, nonce, deadline = (
            struct.unpack(PAYMENT_INTENT_FORMAT, data)
        )
        
        assert discriminator == PAYMENT_INTENT_DISCRIMINATOR
        assert agent_bytes == bytes(agent.pubkey())
        assert gateway_bytes == bytes(gateway)
        assert amount == 1_000_000
        assert nonce == 42
        assert deadline == 1735689600

    def test_serialize_little_endian(self):
        """Values are serialized as little-endian."""
        agent = Keypair()
        gateway = Keypair().pubkey()
        
        intent = PaymentIntent(
            agent_pubkey=agent.pubkey(),
            gateway_id=gateway,
            amount=0x0102030405060708,  # Distinctive pattern
            nonce=1,
            deadline=1,
        )
        
        data = intent.serialize()
        
        # Amount starts at offset 65 (1 + 32 + 32)
        amount_bytes = data[65:73]
        
        # Little-endian: least significant byte first
        assert amount_bytes == bytes([0x08, 0x07, 0x06, 0x05, 0x04, 0x03, 0x02, 0x01])

    def test_serialize_deterministic(self):
        """Same inputs always produce same output."""
        agent = Keypair()
        gateway = Keypair().pubkey()
        
        intent1 = PaymentIntent(
            agent_pubkey=agent.pubkey(),
            gateway_id=gateway,
            amount=100,
            nonce=1,
            deadline=1000,
        )
        
        intent2 = PaymentIntent(
            agent_pubkey=agent.pubkey(),
            gateway_id=gateway,
            amount=100,
            nonce=1,
            deadline=1000,
        )
        
        assert intent1.serialize() == intent2.serialize()


class TestPaymentSigner:
    """Test PaymentSigner functionality."""

    def test_sign_intent_returns_64_bytes(self):
        """Signature is exactly 64 bytes."""
        signer = PaymentSigner()
        keypair = Keypair()
        gateway = Keypair().pubkey()
        
        signature = signer.sign_intent(
            keypair=keypair,
            gateway_id=gateway,
            amount=1000,
            nonce=1,
            deadline=int(time.time()) + 300,
        )
        
        assert isinstance(signature, bytes)
        assert len(signature) == 64

    def test_sign_intent_deterministic(self):
        """Same inputs produce same signature."""
        signer = PaymentSigner()
        keypair = Keypair()
        gateway = Keypair().pubkey()
        deadline = int(time.time()) + 300
        
        sig1 = signer.sign_intent(keypair, gateway, 1000, 1, deadline)
        sig2 = signer.sign_intent(keypair, gateway, 1000, 1, deadline)
        
        assert sig1 == sig2

    def test_sign_intent_different_inputs_different_sigs(self):
        """Different inputs produce different signatures."""
        signer = PaymentSigner()
        keypair = Keypair()
        gateway = Keypair().pubkey()
        deadline = int(time.time()) + 300
        
        sig1 = signer.sign_intent(keypair, gateway, 1000, 1, deadline)
        sig2 = signer.sign_intent(keypair, gateway, 1001, 1, deadline)  # Different amount
        
        assert sig1 != sig2

    def test_sign_intent_different_nonce_different_sig(self):
        """Different nonces produce different signatures (replay protection)."""
        signer = PaymentSigner()
        keypair = Keypair()
        gateway = Keypair().pubkey()
        deadline = int(time.time()) + 300
        
        sig1 = signer.sign_intent(keypair, gateway, 1000, 1, deadline)
        sig2 = signer.sign_intent(keypair, gateway, 1000, 2, deadline)  # Different nonce
        
        assert sig1 != sig2

    def test_sign_intent_negative_amount_raises(self):
        """Negative amount raises ValueError."""
        signer = PaymentSigner()
        keypair = Keypair()
        gateway = Keypair().pubkey()
        
        with pytest.raises(ValueError, match="Amount must be non-negative"):
            signer.sign_intent(keypair, gateway, -1, 1, int(time.time()) + 300)

    def test_sign_intent_negative_nonce_raises(self):
        """Negative nonce raises ValueError."""
        signer = PaymentSigner()
        keypair = Keypair()
        gateway = Keypair().pubkey()
        
        with pytest.raises(ValueError, match="Nonce must be non-negative"):
            signer.sign_intent(keypair, gateway, 1000, -1, int(time.time()) + 300)

    def test_create_signed_intent_with_ttl(self):
        """Create signed intent with automatic deadline."""
        signer = PaymentSigner()
        keypair = Keypair()
        gateway = Keypair().pubkey()
        
        now = int(time.time())
        sig, intent = signer.create_signed_intent(
            keypair=keypair,
            gateway_id=gateway,
            amount=5000,
            nonce=10,
            ttl_seconds=60,
        )
        
        assert len(sig) == 64
        assert intent.amount == 5000
        assert intent.nonce == 10
        # Deadline should be roughly now + 60 seconds
        assert now + 55 <= intent.deadline <= now + 65

    def test_create_signed_intent_with_explicit_deadline(self):
        """Create signed intent with explicit deadline."""
        signer = PaymentSigner()
        keypair = Keypair()
        gateway = Keypair().pubkey()
        
        explicit_deadline = 1800000000
        sig, intent = signer.create_signed_intent(
            keypair=keypair,
            gateway_id=gateway,
            amount=5000,
            nonce=10,
            deadline=explicit_deadline,
        )
        
        assert intent.deadline == explicit_deadline

    def test_verify_signature_valid(self):
        """Valid signature passes verification."""
        signer = PaymentSigner()
        keypair = Keypair()
        gateway = Keypair().pubkey()
        
        sig, intent = signer.create_signed_intent(
            keypair=keypair,
            gateway_id=gateway,
            amount=1000,
            nonce=1,
        )
        
        assert signer.verify_signature(sig, intent) is True

    def test_verify_signature_invalid_tampered_intent(self):
        """Tampered intent fails verification."""
        signer = PaymentSigner()
        keypair = Keypair()
        gateway = Keypair().pubkey()
        
        sig, intent = signer.create_signed_intent(
            keypair=keypair,
            gateway_id=gateway,
            amount=1000,
            nonce=1,
        )
        
        # Create a tampered intent with different amount
        tampered = PaymentIntent(
            agent_pubkey=intent.agent_pubkey,
            gateway_id=intent.gateway_id,
            amount=9999,  # Changed!
            nonce=intent.nonce,
            deadline=intent.deadline,
        )
        
        assert signer.verify_signature(sig, tampered) is False

    def test_verify_signature_wrong_signer(self):
        """Signature from wrong keypair fails verification."""
        signer = PaymentSigner()
        keypair1 = Keypair()
        keypair2 = Keypair()
        gateway = Keypair().pubkey()
        
        # Sign with keypair1
        sig, _ = signer.create_signed_intent(
            keypair=keypair1,
            gateway_id=gateway,
            amount=1000,
            nonce=1,
        )
        
        # But create intent claiming it's from keypair2
        fake_intent = PaymentIntent(
            agent_pubkey=keypair2.pubkey(),  # Wrong pubkey!
            gateway_id=gateway,
            amount=1000,
            nonce=1,
            deadline=int(time.time()) + 300,
        )
        
        assert signer.verify_signature(sig, fake_intent) is False

