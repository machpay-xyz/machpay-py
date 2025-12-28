"""Tests for keypair loading functionality."""

import json

import pytest
from solders.keypair import Keypair

from machpay.auth.keypair import (
    get_public_key,
    keypair_to_base58,
    load_keypair,
)


class TestLoadKeypair:
    """Test load_keypair function."""

    def test_load_from_base58(self):
        """Load keypair from valid Base58 string."""
        # Generate a keypair and export it
        original = Keypair()
        base58_str = str(original)
        
        # Load it back
        loaded = load_keypair(base58_str)
        
        assert loaded.pubkey() == original.pubkey()
        assert bytes(loaded) == bytes(original)

    def test_load_from_json_array_64_bytes(self):
        """Load keypair from 64-byte JSON array (full keypair)."""
        original = Keypair()
        byte_array = list(bytes(original))
        json_str = json.dumps(byte_array)
        
        loaded = load_keypair(json_str)
        
        assert loaded.pubkey() == original.pubkey()

    def test_load_from_json_array_32_bytes(self):
        """Load keypair from 32-byte JSON array (seed only)."""
        # Create a 32-byte seed
        seed = bytes(range(32))
        json_str = json.dumps(list(seed))
        
        loaded = load_keypair(json_str)
        
        # Should derive the same keypair from the same seed
        expected = Keypair.from_seed(seed)
        assert loaded.pubkey() == expected.pubkey()

    def test_load_with_whitespace(self):
        """Handle leading/trailing whitespace."""
        original = Keypair()
        base58_str = f"  {original}  \n"
        
        loaded = load_keypair(base58_str)
        
        assert loaded.pubkey() == original.pubkey()

    def test_empty_secret_raises(self):
        """Raise ValueError for empty secret."""
        with pytest.raises(ValueError, match="cannot be empty"):
            load_keypair("")
        
        with pytest.raises(ValueError, match="cannot be empty"):
            load_keypair("   ")

    def test_invalid_base58_raises(self):
        """Raise ValueError for invalid Base58 characters."""
        # 'O', 'I', 'l', '0' are not valid Base58 characters
        with pytest.raises(ValueError):
            load_keypair("InvalidBase58String0OIl")

    def test_invalid_json_array_raises(self):
        """Raise ValueError for malformed JSON."""
        with pytest.raises(ValueError, match="Invalid JSON"):
            load_keypair("[1, 2, 3")  # Missing closing bracket

    def test_json_not_array_raises(self):
        """Raise ValueError if JSON is not an array."""
        with pytest.raises(ValueError, match="not a JSON object"):
            load_keypair('{"key": "value"}')

    def test_json_wrong_byte_values_raises(self):
        """Raise ValueError for invalid byte values in JSON."""
        with pytest.raises(ValueError, match="between 0 and 255"):
            load_keypair("[1, 2, 300, 4]")  # 300 > 255
        
        with pytest.raises(ValueError, match="between 0 and 255"):
            load_keypair("[1, -1, 3, 4]")  # -1 < 0

    def test_json_wrong_length_raises(self):
        """Raise ValueError for wrong number of bytes."""
        with pytest.raises(ValueError, match="Invalid key length"):
            load_keypair("[1, 2, 3, 4, 5]")  # Neither 32 nor 64 bytes


class TestKeypairHelpers:
    """Test helper functions."""

    def test_keypair_to_base58(self):
        """Export keypair to Base58."""
        kp = Keypair()
        base58 = keypair_to_base58(kp)
        
        assert isinstance(base58, str)
        assert len(base58) > 0
        
        # Should be able to reload it
        reloaded = load_keypair(base58)
        assert reloaded.pubkey() == kp.pubkey()

    def test_get_public_key(self):
        """Get public key as Base58 string."""
        kp = Keypair()
        pubkey = get_public_key(kp)
        
        assert isinstance(pubkey, str)
        # Solana public keys are 32 bytes, Base58 encoded ~44 chars
        assert 30 <= len(pubkey) <= 50
        assert pubkey == str(kp.pubkey())

