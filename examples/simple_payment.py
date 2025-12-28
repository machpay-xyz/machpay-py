#!/usr/bin/env python3
"""
Simple Payment Example
======================

This example demonstrates the most basic MachPay payment flow:
1. Initialize the client
2. Make a paid API call
3. Handle the response

Prerequisites:
- Run `machpay init` to create your agent keypair
- Fund your agent with devnet tokens: `machpay fund`
- Or set MACHPAY_AGENT_SECRET environment variable

Usage:
    python examples/simple_payment.py

For local testing, you can run a mock gateway:
    docker run -p 8080:8080 machpay/mock-gateway
"""

import asyncio
import json
import sys
from datetime import datetime

# Add parent directory to path for local development
sys.path.insert(0, str(__file__).rsplit("/", 2)[0] + "/src")

from machpay import MachPayClient, MachPayError


async def main():
    """Demonstrate a simple paid API call."""
    
    print("=" * 60)
    print("MachPay Simple Payment Example")
    print("=" * 60)
    
    # Initialize client from environment or config file
    # Options:
    #   - MachPayClient.from_env()    # Uses MACHPAY_* env vars
    #   - MachPayClient.from_config() # Uses ~/.config/machpay/
    
    try:
        client = MachPayClient.from_config()
    except Exception:
        print("⚠️  No config found. Trying environment variables...")
        client = MachPayClient.from_env()
    
    async with client:
        # Step 1: Check balance before making calls
        print("\n📊 Checking wallet balance...")
        try:
            wallet = await client.get_wallet_balance()
            print(f"   Wallet: {wallet.wallet_address[:12]}...{wallet.wallet_address[-8:]}")
            print(f"   SOL:    {wallet.sol_balance:.4f}")
            print(f"   USDC:   ${wallet.usdc_balance:.2f}")
            
            if wallet.is_low_usdc:
                print("   ⚠️  Warning: Low USDC balance!")
            if wallet.is_low_sol:
                print("   ⚠️  Warning: Low SOL balance (needed for tx fees)!")
                
        except Exception as e:
            print(f"   ⚠️  Could not fetch balance: {e}")
            print("   Continuing with payment attempt...")
        
        # Step 2: Make a paid API call
        # The SDK handles HTTP 402 payment negotiation automatically
        print("\n💳 Making paid API call...")
        
        # Target URL - use a local mock gateway for testing
        # In production, this would be a real vendor gateway
        target_url = "http://localhost:8080/v1/echo"
        
        # Request payload
        payload = {
            "message": "Hello from MachPay Agent!",
            "timestamp": datetime.utcnow().isoformat(),
            "data": {
                "agent_id": client.address,
                "request_type": "echo_test"
            }
        }
        
        print(f"   URL: {target_url}")
        print(f"   Method: POST")
        print(f"   Payload: {json.dumps(payload, indent=2)[:100]}...")
        
        try:
            # This is where the magic happens:
            # 1. SDK sends initial request
            # 2. If 402 Payment Required, SDK reads x402 header
            # 3. SDK signs and submits payment
            # 4. SDK retries request with payment proof
            # 5. Response is returned
            
            response = await client.pay_and_call(
                url=target_url,
                method="POST",
                json=payload,
                timeout=30.0  # Optional timeout
            )
            
            print(f"\n✅ Request successful!")
            print(f"   Status: {response.status_code}")
            print(f"   Headers: {dict(response.headers)}")
            
            # Parse response
            try:
                result = response.json()
                print(f"   Response: {json.dumps(result, indent=2)}")
            except json.JSONDecodeError:
                print(f"   Response (text): {response.text[:200]}")
                
        except MachPayError as e:
            print(f"\n❌ Payment failed: {e}")
            print("   This could mean:")
            print("   - Insufficient balance")
            print("   - Network connectivity issues")
            print("   - Vendor gateway is down")
            print("   - Invalid payment parameters")
            
        except Exception as e:
            print(f"\n❌ Request failed: {e}")
            print("   Make sure the target gateway is running.")
            print("   For testing, use: docker run -p 8080:8080 machpay/mock-gateway")
    
    print("\n" + "=" * 60)
    print("Example complete!")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())

