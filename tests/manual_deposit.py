#!/usr/bin/env python3
"""
MachPay Bond Manager - Manual Deposit Test Script.

This script tests the on-chain bond deposit functionality:
1. Connects to Solana (localnet or devnet)
2. Creates a BondManager for the agent
3. Deposits USDC into the GlobalBond vault
4. Verifies the on-chain balance

Usage (local with .env file):
    python tests/manual_deposit.py

Usage (in Docker container):
    docker compose -f docker-compose.e2e.yml run --rm \
        --entrypoint python \
        agent-simulator /app/tests/manual_deposit.py

Environment Variables:
    MACHPAY_AGENT_SECRET - Agent's private key (Base58 or JSON array)
    MACHPAY_RPC_URL      - Solana RPC endpoint (default: http://localhost:8899)
    MACHPAY_PROGRAM_ID   - MachPay program ID (optional, loaded from addresses.json)
    DEPOSIT_AMOUNT       - Amount to deposit in atomic USDC (default: 100_000_000)
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from pathlib import Path

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

# =============================================================================
# Configuration
# =============================================================================

# Default deposit: 100 USDC (100,000,000 atomic units)
DEFAULT_DEPOSIT = 100_000_000

# Shared volume path (in Docker)
SHARED_DIR = "/shared"
ADDRESSES_FILE = f"{SHARED_DIR}/addresses.json"


def load_addresses() -> dict | None:
    """Load deployed addresses from shared volume."""
    if Path(ADDRESSES_FILE).exists():
        with open(ADDRESSES_FILE) as f:
            return json.load(f)
    return None


def get_config_from_env():
    """Build config from environment, optionally loading from addresses.json."""
    import os
    
    # Try to load addresses from shared volume
    addresses = load_addresses()
    
    # Get agent secret - priority: env var > shared keypair
    agent_secret = os.environ.get("MACHPAY_AGENT_SECRET")
    
    if not agent_secret:
        # Try to load from shared keypair file
        agent_keypair_path = os.environ.get("AGENT_SECRET_PATH", f"{SHARED_DIR}/keypairs/agent.json")
        if Path(agent_keypair_path).exists():
            with open(agent_keypair_path) as f:
                keypair_data = json.load(f)
            # Convert to JSON string for config
            agent_secret = json.dumps(keypair_data)
            logger.info(f"Loaded agent keypair from {agent_keypair_path}")
    
    if not agent_secret:
        raise ValueError(
            "MACHPAY_AGENT_SECRET not set and no keypair file found. "
            "Set the environment variable or mount /shared/keypairs/agent.json"
        )
    
    # Set environment for MachPayConfig
    os.environ["MACHPAY_AGENT_SECRET"] = agent_secret
    
    # RPC URL
    rpc_url = os.environ.get("MACHPAY_RPC_URL", "http://localhost:8899")
    os.environ["MACHPAY_RPC_URL"] = rpc_url
    
    # Program ID
    if addresses and "program_id" in addresses:
        os.environ.setdefault("MACHPAY_PROGRAM_ID", addresses["program_id"])
        logger.info(f"Using program ID from addresses.json: {addresses['program_id']}")
    
    # Network
    if "localhost" in rpc_url or "solana:8899" in rpc_url:
        os.environ.setdefault("MACHPAY_NETWORK", "localnet")
    
    return addresses


# =============================================================================
# Test Functions
# =============================================================================


async def test_deposit(deposit_amount: int = DEFAULT_DEPOSIT) -> None:
    """
    Test bond deposit functionality.
    
    Args:
        deposit_amount: Amount to deposit in atomic USDC.
    """
    from machpay import MachPayConfig, BondManager, format_usdc
    
    logger.info("=" * 60)
    logger.info(" MachPay Bond Deposit Test")
    logger.info("=" * 60)
    
    # Load configuration
    addresses = get_config_from_env()
    config = MachPayConfig.from_env()
    
    logger.info(f"RPC URL:    {config.rpc_url}")
    logger.info(f"Network:    {config.network}")
    
    # Create BondManager
    bond = BondManager(config)
    
    logger.info(f"Agent:      {bond.pubkey}")
    logger.info(f"Program ID: {bond.program_id}")
    logger.info(f"USDC Mint:  {bond.usdc_mint}")
    logger.info("")
    
    # Check initial balances
    logger.info("📊 Checking initial balances...")
    
    try:
        sol_balance = await bond.get_sol_balance()
        logger.info(f"  SOL Balance:  {sol_balance / 1e9:.4f} SOL")
    except Exception as e:
        logger.warning(f"  SOL Balance:  Error - {e}")
        sol_balance = 0
    
    try:
        usdc_balance = await bond.get_usdc_balance()
        logger.info(f"  USDC Wallet:  {format_usdc(usdc_balance)}")
    except Exception as e:
        logger.warning(f"  USDC Wallet:  Error - {e}")
        usdc_balance = 0
    
    try:
        initial_bond = await bond.get_on_chain_balance()
        logger.info(f"  On-chain Bond: {format_usdc(initial_bond)}")
    except Exception as e:
        logger.warning(f"  On-chain Bond: Error - {e}")
        initial_bond = 0
    
    logger.info("")
    
    # Check if we have enough SOL for transaction fees
    if sol_balance < 10_000_000:  # 0.01 SOL
        logger.error("Insufficient SOL balance for transaction fees!")
        logger.error("Please airdrop SOL to your agent wallet.")
        await bond.close()
        sys.exit(1)
    
    # Check if we have enough USDC
    if usdc_balance < deposit_amount:
        logger.warning(f"Insufficient USDC for deposit ({format_usdc(usdc_balance)} < {format_usdc(deposit_amount)})")
        
        if config.is_mainnet:
            logger.error("Cannot mint test tokens on mainnet. Please fund your wallet.")
            await bond.close()
            sys.exit(1)
        else:
            logger.info("Will attempt to use devnet/localnet faucet...")
    
    # Perform deposit
    logger.info(f"💰 Depositing {format_usdc(deposit_amount)} to GlobalBond...")
    
    try:
        signature = await bond.deposit(deposit_amount)
        logger.info(f"✅ Deposit successful!")
        logger.info(f"   Transaction: {signature}")
    except Exception as e:
        logger.error(f"❌ Deposit failed: {e}")
        await bond.close()
        sys.exit(1)
    
    # Wait a bit for confirmation
    await asyncio.sleep(2)
    
    # Check final balance
    logger.info("")
    logger.info("📊 Checking final balance...")
    
    try:
        final_bond = await bond.get_on_chain_balance()
        logger.info(f"  On-chain Bond: {format_usdc(final_bond)}")
    except Exception as e:
        logger.error(f"  Error checking balance: {e}")
        await bond.close()
        sys.exit(1)
    
    # Verify
    logger.info("")
    expected = initial_bond + deposit_amount
    
    if final_bond >= expected:
        logger.info("=" * 60)
        logger.info("✅ TEST PASSED: Bond balance increased correctly!")
        logger.info(f"   Initial:  {format_usdc(initial_bond)}")
        logger.info(f"   Deposit:  {format_usdc(deposit_amount)}")
        logger.info(f"   Final:    {format_usdc(final_bond)}")
        logger.info("=" * 60)
    else:
        logger.error("=" * 60)
        logger.error("❌ TEST FAILED: Bond balance mismatch!")
        logger.error(f"   Expected: {format_usdc(expected)}")
        logger.error(f"   Actual:   {format_usdc(final_bond)}")
        logger.error("=" * 60)
        await bond.close()
        sys.exit(1)
    
    # Cleanup
    await bond.close()


async def test_balance_only() -> None:
    """Just check balances without depositing."""
    from machpay import MachPayConfig, BondManager, format_usdc
    
    logger.info("=" * 60)
    logger.info(" MachPay Bond Balance Check")
    logger.info("=" * 60)
    
    addresses = get_config_from_env()
    config = MachPayConfig.from_env()
    bond = BondManager(config)
    
    logger.info(f"Agent: {bond.pubkey}")
    logger.info("")
    
    try:
        sol = await bond.get_sol_balance()
        logger.info(f"SOL Balance:     {sol / 1e9:.4f} SOL")
    except Exception as e:
        logger.info(f"SOL Balance:     Error - {e}")
    
    try:
        usdc = await bond.get_usdc_balance()
        logger.info(f"USDC Wallet:     {format_usdc(usdc)}")
    except Exception as e:
        logger.info(f"USDC Wallet:     Error - {e}")
    
    try:
        bond_balance = await bond.get_on_chain_balance()
        logger.info(f"On-chain Bond:   {format_usdc(bond_balance)}")
    except Exception as e:
        logger.info(f"On-chain Bond:   Error - {e}")
    
    await bond.close()


# =============================================================================
# Main
# =============================================================================


def main():
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description="MachPay Bond Deposit Test")
    parser.add_argument(
        "--amount",
        type=int,
        default=int(os.environ.get("DEPOSIT_AMOUNT", DEFAULT_DEPOSIT)),
        help=f"Deposit amount in atomic USDC (default: {DEFAULT_DEPOSIT})",
    )
    parser.add_argument(
        "--balance-only",
        action="store_true",
        help="Only check balance, don't deposit",
    )
    
    args = parser.parse_args()
    
    if args.balance_only:
        asyncio.run(test_balance_only())
    else:
        asyncio.run(test_deposit(args.amount))


if __name__ == "__main__":
    main()





