"""
Core SDK Integration Tests - Phase 1 Verification.

These tests verify the fundamental cryptographic operations work correctly:
1. Keypair loading from various formats
2. Payment intent signing with proper binary serialization
3. Signature verification against the expected message format

These tests ensure compatibility with the Go/Rust backend.
"""

import json
import struct

import pytest
from solders.keypair import Keypair
from solders.pubkey import Pubkey
from solders.signature import Signature

from machpay.auth.keypair import (
    get_public_key,
    keypair_to_base58,
    load_keypair,
)
from machpay.auth.signer import (
    PAYMENT_INTENT_DISCRIMINATOR,
    PAYMENT_INTENT_FORMAT,
    PAYMENT_INTENT_SIZE,
    PaymentIntent,
    PaymentSigner,
)


class TestKeypairLoading:
    """Test keypair loading from various formats."""

    def test_generate_and_load_base58(self):
        """Generate keypair and reload from Base58."""
        # Generate a new keypair
        original = Keypair()
        
        # Export to Base58
        base58_str = keypair_to_base58(original)
        
        # Reload from Base58
        reloaded = load_keypair(base58_str)
        
        # Verify it's the same keypair
        assert reloaded.pubkey() == original.pubkey()
        assert bytes(reloaded) == bytes(original)

    def test_generate_and_load_json_array(self):
        """Generate keypair and reload from JSON array."""
        # Generate a new keypair
        original = Keypair()
        
        # Export to JSON array (Solana CLI format)
        byte_list = list(bytes(original))
        json_str = json.dumps(byte_list)
        
        # Verify it's 64 bytes
        assert len(byte_list) == 64
        
        # Reload from JSON array
        reloaded = load_keypair(json_str)
        
        # Verify it's the same keypair
        assert reloaded.pubkey() == original.pubkey()
        assert bytes(reloaded) == bytes(original)

    def test_load_keypair_32_byte_seed(self):
        """Load keypair from 32-byte seed (deterministic derivation)."""
        # Create a 32-byte seed
        seed = bytes(range(32))
        json_str = json.dumps(list(seed))
        
        # Load from seed
        keypair1 = load_keypair(json_str)
        keypair2 = load_keypair(json_str)
        
        # Same seed should produce same keypair
        assert keypair1.pubkey() == keypair2.pubkey()

    def test_get_public_key_format(self):
        """Public key is returned as Base58 string."""
        keypair = Keypair()
        pubkey_str = get_public_key(keypair)
        
        # Solana public keys are ~44 characters Base58
        assert isinstance(pubkey_str, str)
        assert 30 <= len(pubkey_str) <= 50
        
        # Should match the pubkey from solders
        assert pubkey_str == str(keypair.pubkey())

    def test_roundtrip_base58(self):
        """Full roundtrip: generate -> export -> import -> export."""
        original = Keypair()
        
        # Export
        exported = keypair_to_base58(original)
        
        # Import
        imported = load_keypair(exported)
        
        # Export again
        re_exported = keypair_to_base58(imported)
        
        # Should be identical
        assert exported == re_exported


class TestPaymentIntentSerialization:
    """Test payment intent binary serialization."""

    def test_intent_size(self):
        """PaymentIntent serializes to exactly 89 bytes."""
        keypair = Keypair()
        gateway = Keypair().pubkey()
        
        intent = PaymentIntent(
            agent_pubkey=keypair.pubkey(),
            gateway_id=gateway,
            amount=100,
            nonce=1,
            deadline=999999,
        )
        
        serialized = intent.serialize()
        
        assert len(serialized) == PAYMENT_INTENT_SIZE
        assert len(serialized) == 89

    def test_serialization_format(self):
        """Verify the exact binary format matches specification."""
        keypair = Keypair()
        gateway = Keypair().pubkey()
        
        intent = PaymentIntent(
            agent_pubkey=keypair.pubkey(),
            gateway_id=gateway,
            amount=100,
            nonce=1,
            deadline=999999,
        )
        
        serialized = intent.serialize()
        
        # Manually unpack and verify each field
        unpacked = struct.unpack(PAYMENT_INTENT_FORMAT, serialized)
        
        discriminator = unpacked[0]
        agent_bytes = unpacked[1]
        gateway_bytes = unpacked[2]
        amount = unpacked[3]
        nonce = unpacked[4]
        deadline = unpacked[5]
        
        assert discriminator == PAYMENT_INTENT_DISCRIMINATOR
        assert agent_bytes == bytes(keypair.pubkey())
        assert gateway_bytes == bytes(gateway)
        assert amount == 100
        assert nonce == 1
        assert deadline == 999999

    def test_little_endian_encoding(self):
        """Verify values are encoded as little-endian."""
        keypair = Keypair()
        gateway = Keypair().pubkey()
        
        # Use a distinctive value that shows endianness
        amount = 0x0807060504030201
        
        intent = PaymentIntent(
            agent_pubkey=keypair.pubkey(),
            gateway_id=gateway,
            amount=amount,
            nonce=0,
            deadline=0,
        )
        
        serialized = intent.serialize()
        
        # Amount is at offset 65 (1 + 32 + 32)
        amount_bytes = serialized[65:73]
        
        # Little-endian: least significant byte first
        expected = bytes([0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08])
        assert amount_bytes == expected


class TestPaymentSigning:
    """Test payment intent signing and verification."""

    def test_sign_intent_returns_64_bytes(self):
        """Signature is exactly 64 bytes (Ed25519)."""
        signer = PaymentSigner()
        keypair = Keypair()
        gateway = Keypair().pubkey()
        
        signature = signer.sign_intent(
            keypair=keypair,
            gateway_id=gateway,
            amount=100,
            nonce=1,
            deadline=999999,
        )
        
        assert isinstance(signature, bytes)
        assert len(signature) == 64

    def test_signature_verification_with_manual_message(self):
        """Verify signature using manually constructed message."""
        signer = PaymentSigner()
        keypair = Keypair()
        gateway = Keypair().pubkey()
        
        amount = 100
        nonce = 1
        deadline = 999999
        
        # Sign the intent
        signature_bytes = signer.sign_intent(
            keypair=keypair,
            gateway_id=gateway,
            amount=amount,
            nonce=nonce,
            deadline=deadline,
        )
        
        # Manually construct the message (same as backend would)
        message = struct.pack(
            PAYMENT_INTENT_FORMAT,
            PAYMENT_INTENT_DISCRIMINATOR,
            bytes(keypair.pubkey()),
            bytes(gateway),
            amount,
            nonce,
            deadline,
        )
        
        # Verify the signature
        signature = Signature.from_bytes(signature_bytes)
        is_valid = signature.verify(keypair.pubkey(), message)
        
        assert is_valid is True

    def test_signature_fails_with_wrong_message(self):
        """Signature verification fails if message is tampered."""
        signer = PaymentSigner()
        keypair = Keypair()
        gateway = Keypair().pubkey()
        
        # Sign with amount=100
        signature_bytes = signer.sign_intent(
            keypair=keypair,
            gateway_id=gateway,
            amount=100,
            nonce=1,
            deadline=999999,
        )
        
        # Construct message with DIFFERENT amount (200)
        tampered_message = struct.pack(
            PAYMENT_INTENT_FORMAT,
            PAYMENT_INTENT_DISCRIMINATOR,
            bytes(keypair.pubkey()),
            bytes(gateway),
            200,  # Different amount!
            1,
            999999,
        )
        
        # Verification should FAIL
        signature = Signature.from_bytes(signature_bytes)
        is_valid = signature.verify(keypair.pubkey(), tampered_message)
        
        assert is_valid is False

    def test_signature_fails_with_wrong_pubkey(self):
        """Signature verification fails if pubkey doesn't match."""
        signer = PaymentSigner()
        keypair1 = Keypair()
        keypair2 = Keypair()  # Different keypair
        gateway = Keypair().pubkey()
        
        # Sign with keypair1
        signature_bytes = signer.sign_intent(
            keypair=keypair1,
            gateway_id=gateway,
            amount=100,
            nonce=1,
            deadline=999999,
        )
        
        # Construct message claiming it's from keypair2
        fake_message = struct.pack(
            PAYMENT_INTENT_FORMAT,
            PAYMENT_INTENT_DISCRIMINATOR,
            bytes(keypair2.pubkey()),  # Wrong pubkey!
            bytes(gateway),
            100,
            1,
            999999,
        )
        
        # Verification should FAIL (signature was made by keypair1)
        signature = Signature.from_bytes(signature_bytes)
        is_valid = signature.verify(keypair2.pubkey(), fake_message)
        
        assert is_valid is False

    def test_create_signed_intent_returns_both(self):
        """create_signed_intent returns signature and intent."""
        signer = PaymentSigner()
        keypair = Keypair()
        gateway = Keypair().pubkey()
        
        sig, intent = signer.create_signed_intent(
            keypair=keypair,
            gateway_id=gateway,
            amount=500,
            nonce=42,
            deadline=1234567890,
        )
        
        # Verify signature size
        assert len(sig) == 64
        
        # Verify intent fields
        assert intent.amount == 500
        assert intent.nonce == 42
        assert intent.deadline == 1234567890
        assert intent.agent_pubkey == keypair.pubkey()
        assert intent.gateway_id == gateway
        
        # Verify signature is valid for this intent
        assert signer.verify_signature(sig, intent) is True

    def test_deterministic_signatures(self):
        """Same inputs always produce same signature."""
        signer = PaymentSigner()
        keypair = Keypair()
        gateway = Keypair().pubkey()
        
        sig1 = signer.sign_intent(keypair, gateway, 100, 1, 999999)
        sig2 = signer.sign_intent(keypair, gateway, 100, 1, 999999)
        sig3 = signer.sign_intent(keypair, gateway, 100, 1, 999999)
        
        assert sig1 == sig2 == sig3

    def test_different_nonce_different_signature(self):
        """Different nonces produce different signatures (replay protection)."""
        signer = PaymentSigner()
        keypair = Keypair()
        gateway = Keypair().pubkey()
        
        sig1 = signer.sign_intent(keypair, gateway, 100, 1, 999999)
        sig2 = signer.sign_intent(keypair, gateway, 100, 2, 999999)
        
        assert sig1 != sig2


class TestEndToEndSigning:
    """End-to-end tests simulating the full signing flow."""

    def test_full_flow_sign_and_verify(self):
        """
        Full flow: generate keypair -> sign intent -> verify signature.
        
        This simulates what would happen in production:
        1. Agent generates/loads keypair
        2. Agent signs payment intent
        3. Gateway verifies signature
        """
        # 1. Generate agent keypair
        agent_keypair = Keypair()
        
        # 2. Gateway's public key (would be provided by gateway)
        gateway_pubkey = Keypair().pubkey()
        
        # 3. Payment parameters (would come from 402 challenge)
        amount = 1_000_000  # 1 USDC
        nonce = 12345
        deadline = 1735689600  # Some future timestamp
        
        # 4. Agent signs the payment intent
        signer = PaymentSigner()
        signature_bytes = signer.sign_intent(
            keypair=agent_keypair,
            gateway_id=gateway_pubkey,
            amount=amount,
            nonce=nonce,
            deadline=deadline,
        )
        
        # 5. Gateway reconstructs the message (same serialization)
        gateway_message = struct.pack(
            "<B32s32sQQq",  # Same format as SDK
            0x01,  # discriminator
            bytes(agent_keypair.pubkey()),
            bytes(gateway_pubkey),
            amount,
            nonce,
            deadline,
        )
        
        # 6. Gateway verifies the signature
        signature = Signature.from_bytes(signature_bytes)
        is_valid = signature.verify(agent_keypair.pubkey(), gateway_message)
        
        # 7. Assert verification passes
        assert is_valid is True
        
        # 8. Also verify using the SDK's verify method
        intent = PaymentIntent(
            agent_pubkey=agent_keypair.pubkey(),
            gateway_id=gateway_pubkey,
            amount=amount,
            nonce=nonce,
            deadline=deadline,
        )
        assert signer.verify_signature(signature_bytes, intent) is True

    def test_cross_format_keypair_signing(self):
        """
        Keypair loaded from different formats produces same signatures.
        
        This ensures agents can use Base58 or JSON format interchangeably.
        """
        # Generate original keypair
        original = Keypair()
        
        # Export to both formats
        base58_str = keypair_to_base58(original)
        json_str = json.dumps(list(bytes(original)))
        
        # Load from both formats
        from_base58 = load_keypair(base58_str)
        from_json = load_keypair(json_str)
        
        # Sign with both
        signer = PaymentSigner()
        gateway = Keypair().pubkey()
        
        sig_base58 = signer.sign_intent(from_base58, gateway, 100, 1, 999999)
        sig_json = signer.sign_intent(from_json, gateway, 100, 1, 999999)
        
        # Signatures should be identical
        assert sig_base58 == sig_json

