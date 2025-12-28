"""
Keypair management for MachPay SDK.

Handles loading Solana keypairs from various formats.

Example:
    >>> from machpay.auth.keypair import load_keypair
    >>> keypair = load_keypair("5YourBase58PrivateKey...")
    >>> print(keypair.pubkey())
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from solders.keypair import Keypair

if TYPE_CHECKING:
    pass


def load_keypair(secret: str) -> Keypair:
    """
    Load a Solana keypair from a secret string.
    
    Supports two formats:
    1. Base58 encoded private key (standard 64-byte or 32-byte seed)
    2. JSON array of bytes (e.g., from Solana CLI keypair files)
    
    Args:
        secret: The secret key as Base58 string or JSON array string.
        
    Returns:
        Keypair: A solders Keypair instance.
        
    Raises:
        ValueError: If the secret format is invalid or cannot be parsed.
        
    Examples:
        >>> # Base58 format
        >>> kp = load_keypair("5abc123...")
        
        >>> # JSON array format (from file)
        >>> kp = load_keypair("[1, 2, 3, 4, ...]")
    """
    secret = secret.strip()
    
    if not secret:
        raise ValueError("Secret key cannot be empty")
    
    # Try JSON array format first (starts with '[')
    if secret.startswith("["):
        return _load_from_json_array(secret)
    
    # Reject JSON objects - they're not valid keypair formats
    if secret.startswith("{"):
        raise ValueError(
            "Expected a JSON array of bytes, not a JSON object. "
            "Keypair files should be in format: [1, 2, 3, ...]"
        )
    
    # Otherwise, try Base58 format
    return _load_from_base58(secret)


def _load_from_json_array(secret: str) -> Keypair:
    """
    Load keypair from JSON array format.
    
    This is the format used by Solana CLI keypair files.
    Expected: 64 bytes (full keypair) or 32 bytes (seed only).
    
    Args:
        secret: JSON string like "[1, 2, 3, ...]"
        
    Returns:
        Keypair instance.
        
    Raises:
        ValueError: If JSON is invalid or byte array is wrong length.
    """
    try:
        byte_array = json.loads(secret)
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON array format: {e}") from e
    
    if not isinstance(byte_array, list):
        raise ValueError("Expected a JSON array of bytes")
    
    if not all(isinstance(b, int) and 0 <= b <= 255 for b in byte_array):
        raise ValueError("JSON array must contain integers between 0 and 255")
    
    byte_count = len(byte_array)
    secret_bytes = bytes(byte_array)
    
    if byte_count == 64:
        # Full keypair (32-byte secret + 32-byte public)
        return Keypair.from_bytes(secret_bytes)
    elif byte_count == 32:
        # Seed only - derive keypair from seed
        return Keypair.from_seed(secret_bytes)
    else:
        raise ValueError(
            f"Invalid key length: {byte_count} bytes. "
            "Expected 64 bytes (full keypair) or 32 bytes (seed)."
        )


def _load_from_base58(secret: str) -> Keypair:
    """
    Load keypair from Base58 encoded string.
    
    Args:
        secret: Base58 encoded private key.
        
    Returns:
        Keypair instance.
        
    Raises:
        ValueError: If Base58 decoding fails or key is invalid.
    """
    try:
        # solders.Keypair.from_base58_string expects the full keypair
        return Keypair.from_base58_string(secret)
    except Exception as e:
        # Provide a more helpful error message
        error_msg = str(e).lower()
        
        if "base58" in error_msg or "decode" in error_msg:
            raise ValueError(
                f"Invalid Base58 encoding: {e}. "
                "Ensure the key contains only valid Base58 characters."
            ) from e
        elif "length" in error_msg or "size" in error_msg:
            raise ValueError(
                f"Invalid key length: {e}. "
                "Expected a 64-byte keypair encoded as Base58."
            ) from e
        else:
            raise ValueError(f"Failed to load keypair: {e}") from e


def keypair_to_base58(keypair: Keypair) -> str:
    """
    Export a keypair to Base58 string.
    
    Args:
        keypair: The keypair to export.
        
    Returns:
        Base58 encoded string of the full 64-byte keypair.
    """
    return str(keypair)


def get_public_key(keypair: Keypair) -> str:
    """
    Get the public key (address) from a keypair as a Base58 string.
    
    Args:
        keypair: The keypair.
        
    Returns:
        Base58 encoded public key (Solana address).
    """
    return str(keypair.pubkey())

