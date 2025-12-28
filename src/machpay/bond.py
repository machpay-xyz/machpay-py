"""
MachPay Bond Manager - On-chain collateral management for AI Agents.

Enables agents to deposit and withdraw USDC collateral from the GlobalBond vault,
which is required for Gateways to accept their payments.

Example:
    >>> from machpay.bond import BondManager
    >>> from machpay.config import MachPayConfig
    >>> 
    >>> config = MachPayConfig.from_env()
    >>> bond = BondManager(config)
    >>> 
    >>> # Check current on-chain balance
    >>> balance = await bond.get_on_chain_balance()
    >>> print(f"On-chain bond: {balance / 1e6:.2f} USDC")
    >>> 
    >>> # Deposit more collateral
    >>> sig = await bond.deposit(1_000_000)  # 1 USDC
    >>> print(f"Deposited! Tx: {sig}")
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from solana.rpc.async_api import AsyncClient
from solana.rpc.commitment import Confirmed
from solana.rpc.types import TxOpts
from solders.instruction import AccountMeta, Instruction
from solders.message import Message
from solders.pubkey import Pubkey
from solders.system_program import ID as SYSTEM_PROGRAM_ID
from solders.transaction import Transaction

from machpay.auth.keypair import load_keypair
from machpay.config import MachPayConfig
from machpay.exceptions import (
    ConfigurationError,
    InsufficientFundsError,
    MachPayError,
)

if TYPE_CHECKING:
    from solders.keypair import Keypair


# =============================================================================
# Constants
# =============================================================================

# MachPay Program ID (from Anchor.toml)
DEFAULT_PROGRAM_ID = Pubkey.from_string("FYzXEBee63eoxAcmZMZp5HYmsvEorUgnBkGTE8jW8dzA")

# SPL Token Program
TOKEN_PROGRAM_ID = Pubkey.from_string("TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA")
ASSOCIATED_TOKEN_PROGRAM_ID = Pubkey.from_string("ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL")

# USDC Mint Addresses
USDC_MINT_MAINNET = Pubkey.from_string("EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v")
USDC_MINT_DEVNET = Pubkey.from_string("4zMMC9srt5Ri5X14GAgXhaHii3GnPAEERYPJgZJDncDU")

# Anchor discriminators (first 8 bytes of sha256("global:instruction_name"))
DEPOSIT_BOND_DISCRIMINATOR = bytes([218, 231, 25, 86, 10, 146, 180, 156])
WITHDRAW_BOND_DISCRIMINATOR = bytes([168, 186, 32, 120, 175, 14, 52, 45])

# Account sizes
AGENT_ACCOUNT_SIZE = 65  # 8 + 32 + 8 + 8 + 8 + 1
ANCHOR_DISCRIMINATOR_SIZE = 8


# =============================================================================
# Data Classes
# =============================================================================

@dataclass
class AgentAccountData:
    """
    Deserialized on-chain AgentAccount data.
    
    Attributes:
        authority: Agent's public key (signer).
        bond_balance: Current bond balance in atomic USDC.
        last_settled_nonce: Last used nonce for settlements.
        settled_cumulative_amount: Total cumulative amount settled.
        bump: PDA bump seed.
    """
    authority: Pubkey
    bond_balance: int
    last_settled_nonce: int
    settled_cumulative_amount: int
    bump: int
    
    @classmethod
    def from_bytes(cls, data: bytes) -> "AgentAccountData":
        """
        Deserialize AgentAccount from raw account data.
        
        Args:
            data: Raw account data bytes (65 bytes).
            
        Returns:
            AgentAccountData instance.
            
        Raises:
            ValueError: If data is malformed.
        """
        if len(data) < ANCHOR_DISCRIMINATOR_SIZE + AGENT_ACCOUNT_SIZE - 8:
            raise ValueError(f"Invalid account data length: {len(data)}")
        
        # Skip 8-byte Anchor discriminator
        offset = ANCHOR_DISCRIMINATOR_SIZE
        
        # authority: Pubkey (32 bytes)
        authority = Pubkey(data[offset:offset + 32])
        offset += 32
        
        # bond_balance: u64 (8 bytes, little-endian)
        bond_balance = struct.unpack("<Q", data[offset:offset + 8])[0]
        offset += 8
        
        # last_settled_nonce: u64 (8 bytes)
        last_settled_nonce = struct.unpack("<Q", data[offset:offset + 8])[0]
        offset += 8
        
        # settled_cumulative_amount: u64 (8 bytes)
        settled_cumulative_amount = struct.unpack("<Q", data[offset:offset + 8])[0]
        offset += 8
        
        # bump: u8 (1 byte)
        bump = data[offset]
        
        return cls(
            authority=authority,
            bond_balance=bond_balance,
            last_settled_nonce=last_settled_nonce,
            settled_cumulative_amount=settled_cumulative_amount,
            bump=bump,
        )


@dataclass
class GlobalBondData:
    """
    Deserialized on-chain GlobalBond data.
    
    Attributes:
        authority: Protocol admin authority.
        mint: Token mint this bond accepts.
        total_staked: Total tokens staked across all agents.
        bump: PDA bump seed.
    """
    authority: Pubkey
    mint: Pubkey
    total_staked: int
    bump: int
    
    @classmethod
    def from_bytes(cls, data: bytes) -> "GlobalBondData":
        """Deserialize GlobalBond from raw account data."""
        if len(data) < 81:
            raise ValueError(f"Invalid GlobalBond data length: {len(data)}")
        
        offset = ANCHOR_DISCRIMINATOR_SIZE
        
        authority = Pubkey(data[offset:offset + 32])
        offset += 32
        
        mint = Pubkey(data[offset:offset + 32])
        offset += 32
        
        total_staked = struct.unpack("<Q", data[offset:offset + 8])[0]
        offset += 8
        
        bump = data[offset]
        
        return cls(
            authority=authority,
            mint=mint,
            total_staked=total_staked,
            bump=bump,
        )


# =============================================================================
# Bond Manager
# =============================================================================

class BondManager:
    """
    Manages on-chain bond deposits and withdrawals for an agent.
    
    The BondManager interacts with the MachPay Solana program to:
    - Deposit USDC collateral into the GlobalBond vault
    - Withdraw USDC collateral from the vault
    - Query the agent's current on-chain bond balance
    - Create token accounts if needed
    - Mint test tokens on devnet/localnet
    
    Args:
        config: MachPay configuration with agent credentials.
        program_id: Optional override for the MachPay program ID.
        usdc_mint: Optional override for the USDC mint address.
        
    Example:
        >>> config = MachPayConfig.from_env()
        >>> bond = BondManager(config)
        >>> 
        >>> # Get current balance
        >>> balance = await bond.get_on_chain_balance()
        >>> print(f"Balance: {balance / 1e6:.2f} USDC")
        >>> 
        >>> # Deposit 10 USDC
        >>> sig = await bond.deposit(10_000_000)
    """
    
    def __init__(
        self,
        config: MachPayConfig,
        program_id: Optional[Pubkey] = None,
        usdc_mint: Optional[Pubkey] = None,
    ):
        """
        Initialize BondManager with configuration.
        
        Args:
            config: MachPay configuration.
            program_id: MachPay program ID (default: mainnet program).
            usdc_mint: USDC mint address (auto-detected from network).
        """
        self.config = config
        self._keypair: Optional[Keypair] = None
        self._client: Optional[AsyncClient] = None
        
        # Set program ID
        self.program_id = program_id or self._get_program_id_from_env()
        
        # Set USDC mint based on network
        if usdc_mint:
            self.usdc_mint = usdc_mint
        elif config.is_mainnet:
            self.usdc_mint = USDC_MINT_MAINNET
        else:
            self.usdc_mint = USDC_MINT_DEVNET
    
    def _get_program_id_from_env(self) -> Pubkey:
        """Get program ID from environment or use default."""
        import os
        program_id_str = os.environ.get("MACHPAY_PROGRAM_ID")
        if program_id_str:
            return Pubkey.from_string(program_id_str)
        return DEFAULT_PROGRAM_ID
    
    @property
    def keypair(self) -> "Keypair":
        """Lazy-load the agent keypair."""
        if self._keypair is None:
            try:
                self._keypair = load_keypair(self.config.agent_secret)
            except Exception as e:
                raise ConfigurationError(f"Failed to load agent keypair: {e}") from e
        return self._keypair
    
    @property
    def pubkey(self) -> Pubkey:
        """Get the agent's public key."""
        return self.keypair.pubkey()
    
    async def _get_client(self) -> AsyncClient:
        """Get or create the Solana RPC client."""
        if self._client is None:
            self._client = AsyncClient(self.config.rpc_url, commitment=Confirmed)
        return self._client
    
    async def close(self) -> None:
        """Close the RPC client connection."""
        if self._client:
            await self._client.close()
            self._client = None
    
    # =========================================================================
    # PDA Derivation
    # =========================================================================
    
    def get_agent_pda(self) -> tuple[Pubkey, int]:
        """
        Derive the Agent PDA address.
        
        Returns:
            Tuple of (PDA address, bump seed).
        """
        return Pubkey.find_program_address(
            [b"agent", bytes(self.pubkey)],
            self.program_id,
        )
    
    def get_global_bond_pda(self) -> tuple[Pubkey, int]:
        """
        Derive the GlobalBond PDA address.
        
        Returns:
            Tuple of (PDA address, bump seed).
        """
        return Pubkey.find_program_address(
            [b"bond", bytes(self.usdc_mint)],
            self.program_id,
        )
    
    def get_vault_address(self, global_bond_pda: Pubkey) -> Pubkey:
        """
        Derive the vault Associated Token Account address.
        
        Args:
            global_bond_pda: The GlobalBond PDA address.
            
        Returns:
            Vault token account address.
        """
        return Pubkey.find_program_address(
            [
                bytes(global_bond_pda),
                bytes(TOKEN_PROGRAM_ID),
                bytes(self.usdc_mint),
            ],
            ASSOCIATED_TOKEN_PROGRAM_ID,
        )[0]
    
    def get_user_token_account(self) -> Pubkey:
        """
        Derive the agent's Associated Token Account for USDC.
        
        Returns:
            Agent's token account address.
        """
        return Pubkey.find_program_address(
            [
                bytes(self.pubkey),
                bytes(TOKEN_PROGRAM_ID),
                bytes(self.usdc_mint),
            ],
            ASSOCIATED_TOKEN_PROGRAM_ID,
        )[0]
    
    # =========================================================================
    # On-chain Queries
    # =========================================================================
    
    async def get_on_chain_balance(self) -> int:
        """
        Get the agent's current on-chain bond balance.
        
        Returns:
            Bond balance in atomic USDC units (1 USDC = 1,000,000).
            Returns 0 if agent is not registered.
            
        Raises:
            MachPayError: If RPC request fails.
            
        Example:
            >>> balance = await bond.get_on_chain_balance()
            >>> print(f"Bond: {balance / 1e6:.2f} USDC")
        """
        client = await self._get_client()
        agent_pda, _ = self.get_agent_pda()
        
        try:
            response = await client.get_account_info(agent_pda)
            
            if response.value is None:
                # Agent not registered yet
                return 0
            
            account_data = AgentAccountData.from_bytes(bytes(response.value.data))
            return account_data.bond_balance
            
        except Exception as e:
            if "not found" in str(e).lower():
                return 0
            raise MachPayError(f"Failed to fetch on-chain balance: {e}") from e
    
    async def get_agent_account(self) -> Optional[AgentAccountData]:
        """
        Get the full agent account data.
        
        Returns:
            AgentAccountData if registered, None otherwise.
        """
        client = await self._get_client()
        agent_pda, _ = self.get_agent_pda()
        
        try:
            response = await client.get_account_info(agent_pda)
            
            if response.value is None:
                return None
            
            return AgentAccountData.from_bytes(bytes(response.value.data))
            
        except Exception:
            return None
    
    async def get_global_bond(self) -> Optional[GlobalBondData]:
        """
        Get the GlobalBond account data.
        
        Returns:
            GlobalBondData if initialized, None otherwise.
        """
        client = await self._get_client()
        global_bond_pda, _ = self.get_global_bond_pda()
        
        try:
            response = await client.get_account_info(global_bond_pda)
            
            if response.value is None:
                return None
            
            return GlobalBondData.from_bytes(bytes(response.value.data))
            
        except Exception:
            return None
    
    async def get_usdc_balance(self) -> int:
        """
        Get the agent's USDC wallet balance (not bond).
        
        Returns:
            USDC balance in atomic units.
        """
        client = await self._get_client()
        token_account = self.get_user_token_account()
        
        try:
            response = await client.get_token_account_balance(token_account)
            if response.value:
                return int(response.value.amount)
            return 0
        except Exception:
            return 0
    
    async def get_sol_balance(self) -> int:
        """
        Get the agent's SOL balance in lamports.
        
        Returns:
            SOL balance in lamports.
        """
        client = await self._get_client()
        
        try:
            response = await client.get_balance(self.pubkey)
            return response.value
        except Exception:
            return 0
    
    # =========================================================================
    # Transactions
    # =========================================================================
    
    async def deposit(self, amount_atomic: int) -> str:
        """
        Deposit USDC into the GlobalBond vault.
        
        This locks funds as collateral that Gateways require for payment validation.
        
        Args:
            amount_atomic: Amount to deposit in atomic units (1 USDC = 1,000,000).
            
        Returns:
            Transaction signature string.
            
        Raises:
            InsufficientFundsError: If wallet doesn't have enough USDC.
            MachPayError: If transaction fails.
            
        Example:
            >>> # Deposit 10 USDC
            >>> sig = await bond.deposit(10_000_000)
            >>> print(f"Tx: {sig}")
        """
        if amount_atomic <= 0:
            raise ValueError("Amount must be positive")
        
        client = await self._get_client()
        
        # Check if we need to create token account first
        await self._ensure_token_account(client)
        
        # Check balance
        current_balance = await self.get_usdc_balance()
        if current_balance < amount_atomic:
            # On devnet/localnet, try to mint test tokens
            if not self.config.is_mainnet:
                await self._mint_test_tokens(client, amount_atomic - current_balance + 1_000_000)
            else:
                raise InsufficientFundsError(
                    f"Insufficient USDC balance. Have: {current_balance}, Need: {amount_atomic}"
                )
        
        # Build deposit instruction
        instruction = self._build_deposit_instruction(amount_atomic)
        
        try:
            # Get recent blockhash
            blockhash_response = await client.get_latest_blockhash()
            blockhash = blockhash_response.value.blockhash
            
            # Build and sign transaction using solders
            tx = Transaction.new_signed_with_payer(
                [instruction],
                self.pubkey,
                [self.keypair],
                blockhash,
            )
            
            # Send transaction
            response = await client.send_raw_transaction(
                bytes(tx),
                opts=TxOpts(skip_preflight=False, preflight_commitment=Confirmed),
            )
            
            # Confirm transaction
            await client.confirm_transaction(response.value, commitment=Confirmed)
            
            return str(response.value)
            
        except Exception as e:
            raise MachPayError(f"Deposit transaction failed: {e}") from e
    
    async def withdraw(self, amount_atomic: int) -> str:
        """
        Withdraw USDC from the GlobalBond vault.
        
        Args:
            amount_atomic: Amount to withdraw in atomic units.
            
        Returns:
            Transaction signature string.
            
        Raises:
            InsufficientFundsError: If bond doesn't have enough USDC.
            MachPayError: If transaction fails.
        """
        if amount_atomic <= 0:
            raise ValueError("Amount must be positive")
        
        # Check on-chain balance
        current_bond = await self.get_on_chain_balance()
        if current_bond < amount_atomic:
            raise InsufficientFundsError(
                f"Insufficient bond balance. Have: {current_bond}, Need: {amount_atomic}"
            )
        
        client = await self._get_client()
        
        # Build withdraw instruction
        instruction = self._build_withdraw_instruction(amount_atomic)
        
        try:
            # Get recent blockhash
            blockhash_response = await client.get_latest_blockhash()
            blockhash = blockhash_response.value.blockhash
            
            # Build and sign transaction using solders
            tx = Transaction.new_signed_with_payer(
                [instruction],
                self.pubkey,
                [self.keypair],
                blockhash,
            )
            
            # Send transaction
            response = await client.send_raw_transaction(
                bytes(tx),
                opts=TxOpts(skip_preflight=False, preflight_commitment=Confirmed),
            )
            
            await client.confirm_transaction(response.value, commitment=Confirmed)
            
            return str(response.value)
            
        except Exception as e:
            raise MachPayError(f"Withdraw transaction failed: {e}") from e
    
    # =========================================================================
    # Instruction Builders
    # =========================================================================
    
    def _build_deposit_instruction(self, amount: int) -> Instruction:
        """Build the deposit_bond instruction."""
        agent_pda, _ = self.get_agent_pda()
        global_bond_pda, _ = self.get_global_bond_pda()
        vault = self.get_vault_address(global_bond_pda)
        user_token_account = self.get_user_token_account()
        
        # Instruction data: discriminator (8 bytes) + amount (8 bytes, little-endian)
        data = DEPOSIT_BOND_DISCRIMINATOR + struct.pack("<Q", amount)
        
        accounts = [
            AccountMeta(pubkey=agent_pda, is_signer=False, is_writable=True),
            AccountMeta(pubkey=global_bond_pda, is_signer=False, is_writable=True),
            AccountMeta(pubkey=vault, is_signer=False, is_writable=True),
            AccountMeta(pubkey=user_token_account, is_signer=False, is_writable=True),
            AccountMeta(pubkey=self.pubkey, is_signer=True, is_writable=True),
            AccountMeta(pubkey=TOKEN_PROGRAM_ID, is_signer=False, is_writable=False),
        ]
        
        return Instruction(
            program_id=self.program_id,
            accounts=accounts,
            data=data,
        )
    
    def _build_withdraw_instruction(self, amount: int) -> Instruction:
        """Build the withdraw_bond instruction."""
        agent_pda, _ = self.get_agent_pda()
        global_bond_pda, _ = self.get_global_bond_pda()
        vault = self.get_vault_address(global_bond_pda)
        user_token_account = self.get_user_token_account()
        
        # Instruction data: discriminator (8 bytes) + amount (8 bytes, little-endian)
        data = WITHDRAW_BOND_DISCRIMINATOR + struct.pack("<Q", amount)
        
        accounts = [
            AccountMeta(pubkey=agent_pda, is_signer=False, is_writable=True),
            AccountMeta(pubkey=global_bond_pda, is_signer=False, is_writable=True),
            AccountMeta(pubkey=vault, is_signer=False, is_writable=True),
            AccountMeta(pubkey=user_token_account, is_signer=False, is_writable=True),
            AccountMeta(pubkey=self.pubkey, is_signer=True, is_writable=True),
            AccountMeta(pubkey=TOKEN_PROGRAM_ID, is_signer=False, is_writable=False),
        ]
        
        return Instruction(
            program_id=self.program_id,
            accounts=accounts,
            data=data,
        )
    
    # =========================================================================
    # Helper Methods
    # =========================================================================
    
    async def _ensure_token_account(self, client: AsyncClient) -> None:
        """Ensure the agent has a USDC token account, create if needed."""
        token_account = self.get_user_token_account()
        
        try:
            response = await client.get_account_info(token_account)
            if response.value is not None:
                return  # Account exists
        except Exception:
            pass
        
        # Create Associated Token Account
        create_ata_ix = self._build_create_ata_instruction()
        
        blockhash_response = await client.get_latest_blockhash()
        blockhash = blockhash_response.value.blockhash
        
        tx = Transaction.new_signed_with_payer(
            [create_ata_ix],
            self.pubkey,
            [self.keypair],
            blockhash,
        )
        
        await client.send_raw_transaction(
            bytes(tx),
            opts=TxOpts(skip_preflight=False, preflight_commitment=Confirmed),
        )
    
    def _build_create_ata_instruction(self) -> Instruction:
        """Build create ATA instruction."""
        token_account = self.get_user_token_account()
        
        # Create Associated Token Account instruction
        accounts = [
            AccountMeta(pubkey=self.pubkey, is_signer=True, is_writable=True),
            AccountMeta(pubkey=token_account, is_signer=False, is_writable=True),
            AccountMeta(pubkey=self.pubkey, is_signer=False, is_writable=False),
            AccountMeta(pubkey=self.usdc_mint, is_signer=False, is_writable=False),
            AccountMeta(pubkey=SYSTEM_PROGRAM_ID, is_signer=False, is_writable=False),
            AccountMeta(pubkey=TOKEN_PROGRAM_ID, is_signer=False, is_writable=False),
        ]
        
        return Instruction(
            program_id=ASSOCIATED_TOKEN_PROGRAM_ID,
            accounts=accounts,
            data=bytes(),  # No data for create ATA
        )
    
    async def _mint_test_tokens(self, client: AsyncClient, amount: int) -> None:
        """
        Mint test USDC tokens on devnet/localnet.
        
        This is a no-op on mainnet. On devnet, you'll need to use
        the SPL token faucet or airdrop mechanism.
        """
        # Note: This is a placeholder. In practice, you'd need either:
        # 1. A faucet endpoint for test USDC
        # 2. The mint authority to mint directly
        # 3. Pre-funded wallets for testing
        
        # For now, just log a warning
        import logging
        logging.warning(
            f"Cannot mint test tokens. Please fund your wallet with USDC. "
            f"Needed: {amount / 1e6:.2f} USDC"
        )


# =============================================================================
# Utility Functions
# =============================================================================

def format_usdc(atomic: int) -> str:
    """
    Format atomic USDC amount as human-readable string.
    
    Args:
        atomic: Amount in atomic units.
        
    Returns:
        Formatted string like "10.50 USDC".
    """
    return f"{atomic / 1_000_000:.2f} USDC"


def parse_usdc(amount_str: str) -> int:
    """
    Parse USDC amount string to atomic units.
    
    Args:
        amount_str: Amount like "10.50" or "10".
        
    Returns:
        Amount in atomic units.
    """
    return int(float(amount_str) * 1_000_000)

