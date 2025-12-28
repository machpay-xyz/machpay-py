#!/usr/bin/env python3
"""
OpenAI Agent Example
====================

This example simulates an autonomous AI agent that needs to use a paid LLM API.
It demonstrates the full vendor discovery and payment flow:

1. Search for vendors offering GPT-4 or similar models
2. Select the cheapest (or most reliable) vendor
3. Make a paid API call to that vendor
4. Process the response

This pattern is common for agents that need to:
- Call premium LLM APIs (GPT-4, Claude, etc.)
- Use paid data services
- Access rate-limited APIs without managing API keys

Prerequisites:
- Run `machpay init` to create your agent keypair
- Fund your agent: `machpay fund`
- MachPay backend must be running for vendor discovery

Usage:
    python examples/openai_agent.py
"""

import asyncio
import json
import sys
from dataclasses import dataclass
from typing import Optional

# Add parent directory to path for local development
sys.path.insert(0, str(__file__).rsplit("/", 2)[0] + "/src")

from machpay import MachPayClient, MachPayError, VendorSearchResult


# =============================================================================
# Agent Configuration
# =============================================================================

@dataclass
class AgentConfig:
    """Configuration for the AI agent."""
    max_cost_per_request: float = 0.01  # Maximum $0.01 per request
    min_reliability: float = 95.0       # Minimum 95% success rate
    preferred_models: list[str] = None  # Preferred model names
    
    def __post_init__(self):
        if self.preferred_models is None:
            self.preferred_models = ["gpt-4", "gpt-4-turbo", "claude-3"]


# =============================================================================
# Vendor Selection Logic
# =============================================================================

def select_best_vendor(
    vendors: list[VendorSearchResult],
    config: AgentConfig,
    strategy: str = "cheapest"
) -> Optional[VendorSearchResult]:
    """
    Select the best vendor based on the agent's requirements.
    
    Strategies:
    - "cheapest": Lowest price that meets reliability threshold
    - "reliable": Highest reliability that meets price threshold
    - "balanced": Best price/reliability ratio
    """
    
    # Filter vendors by constraints
    valid_vendors = [
        v for v in vendors
        if v.price_per_call <= config.max_cost_per_request
        and v.success_rate >= config.min_reliability
    ]
    
    if not valid_vendors:
        print(f"   ⚠️  No vendors meet criteria:")
        print(f"      Max price: ${config.max_cost_per_request:.4f}")
        print(f"      Min reliability: {config.min_reliability:.1f}%")
        return None
    
    if strategy == "cheapest":
        return min(valid_vendors, key=lambda v: v.price_per_call)
    elif strategy == "reliable":
        return max(valid_vendors, key=lambda v: v.success_rate)
    elif strategy == "balanced":
        # Score = reliability / price (higher is better)
        return max(valid_vendors, key=lambda v: v.success_rate / (v.price_per_call + 0.0001))
    else:
        return valid_vendors[0]


# =============================================================================
# Mock Data (for when API is unavailable)
# =============================================================================

MOCK_VENDORS = [
    VendorSearchResult(
        vendor_id=1,
        service_name="GPT-4 Turbo Gateway",
        base_url="https://gpt4.gateway.example.com/v1",
        price_per_call=0.005,
        success_rate=99.2,
        total_requests=12500,
        description="Premium GPT-4 Turbo access via MachPay"
    ),
    VendorSearchResult(
        vendor_id=2,
        service_name="Claude-3 Gateway",
        base_url="https://claude.gateway.example.com/v1",
        price_per_call=0.003,
        success_rate=98.7,
        total_requests=8900,
        description="Anthropic Claude-3 via MachPay"
    ),
    VendorSearchResult(
        vendor_id=3,
        service_name="Llama-3 70B Gateway",
        base_url="https://llama.gateway.example.com/v1",
        price_per_call=0.001,
        success_rate=97.5,
        total_requests=25600,
        description="Open-source Llama-3 70B inference"
    ),
]

MOCK_LLM_RESPONSE = {
    "id": "chatcmpl-abc123",
    "object": "chat.completion",
    "created": 1703000000,
    "model": "gpt-4-turbo",
    "choices": [
        {
            "index": 0,
            "message": {
                "role": "assistant",
                "content": "MachPay enables autonomous AI agents to pay for API services "
                           "using Solana micropayments, eliminating the need for API keys "
                           "or credit card subscriptions. Agents can discover vendors, "
                           "compare prices, and pay per-request automatically."
            },
            "finish_reason": "stop"
        }
    ],
    "usage": {
        "prompt_tokens": 25,
        "completion_tokens": 48,
        "total_tokens": 73
    }
}


# =============================================================================
# Main Agent Logic
# =============================================================================

async def run_agent():
    """Run the autonomous agent example."""
    
    print("=" * 70)
    print("🤖 MachPay OpenAI Agent Example")
    print("=" * 70)
    
    config = AgentConfig(
        max_cost_per_request=0.01,
        min_reliability=95.0,
        preferred_models=["gpt-4", "gpt-4-turbo"]
    )
    
    print(f"\n📋 Agent Configuration:")
    print(f"   Max cost per request: ${config.max_cost_per_request:.4f}")
    print(f"   Min reliability: {config.min_reliability:.1f}%")
    print(f"   Preferred models: {', '.join(config.preferred_models)}")
    
    # Initialize client
    try:
        client = MachPayClient.from_config()
    except Exception:
        print("\n⚠️  No config found. Using environment variables...")
        try:
            client = MachPayClient.from_env()
        except Exception as e:
            print(f"\n❌ Could not initialize client: {e}")
            print("   Running in DEMO MODE with mock data...")
            await demo_mode(config)
            return
    
    async with client:
        # Step 1: Check balance
        print("\n💰 Step 1: Checking wallet balance...")
        try:
            wallet = await client.get_wallet_balance()
            print(f"   Balance: ${wallet.usdc_balance:.2f} USDC, {wallet.sol_balance:.4f} SOL")
            
            if wallet.usdc_balance < config.max_cost_per_request:
                print(f"   ❌ Insufficient balance for requests (need ${config.max_cost_per_request:.4f})")
                return
        except Exception as e:
            print(f"   ⚠️  Balance check failed: {e}")
        
        # Step 2: Discover vendors
        print("\n🔍 Step 2: Searching for LLM vendors...")
        try:
            vendors = await client.search_vendors("gpt-4", limit=10)
            print(f"   Found {len(vendors)} vendor(s)")
        except Exception as e:
            print(f"   ⚠️  Vendor search failed: {e}")
            print("   Using mock vendor data for demo...")
            vendors = MOCK_VENDORS
        
        # Display vendors
        print("\n   Available Vendors:")
        print("   " + "-" * 65)
        print(f"   {'ID':<4} {'Service Name':<25} {'Price':<10} {'Reliability':<12} {'Requests':<10}")
        print("   " + "-" * 65)
        for v in vendors:
            print(f"   {v.vendor_id:<4} {v.service_name:<25} ${v.price_per_call:<9.4f} {v.success_rate:<11.1f}% {v.total_requests:<10,}")
        print("   " + "-" * 65)
        
        # Step 3: Select best vendor
        print("\n🎯 Step 3: Selecting best vendor (strategy: cheapest)...")
        best_vendor = select_best_vendor(vendors, config, strategy="cheapest")
        
        if not best_vendor:
            print("   ❌ No suitable vendors found!")
            return
        
        print(f"   ✅ Selected: {best_vendor.service_name}")
        print(f"      Price: ${best_vendor.price_per_call:.4f}/call")
        print(f"      Reliability: {best_vendor.success_rate:.1f}%")
        print(f"      URL: {best_vendor.base_url}")
        
        # Step 4: Make the paid API call
        print("\n📡 Step 4: Making paid API call...")
        
        # Construct the request (OpenAI-compatible format)
        chat_request = {
            "model": "gpt-4-turbo",
            "messages": [
                {
                    "role": "system",
                    "content": "You are a helpful assistant that explains technical concepts clearly."
                },
                {
                    "role": "user",
                    "content": "Explain what MachPay does in 2-3 sentences."
                }
            ],
            "max_tokens": 100,
            "temperature": 0.7
        }
        
        endpoint = f"{best_vendor.base_url}/chat/completions"
        print(f"   Endpoint: {endpoint}")
        print(f"   Model: {chat_request['model']}")
        print(f"   Prompt: \"{chat_request['messages'][1]['content']}\"")
        
        try:
            response = await client.pay_and_call(
                url=endpoint,
                method="POST",
                json=chat_request,
                timeout=60.0
            )
            
            print(f"\n✅ Request successful! Status: {response.status_code}")
            
            try:
                result = response.json()
                assistant_message = result["choices"][0]["message"]["content"]
                usage = result.get("usage", {})
                
                print(f"\n🤖 Assistant Response:")
                print(f"   \"{assistant_message}\"")
                print(f"\n📊 Usage:")
                print(f"   Prompt tokens: {usage.get('prompt_tokens', 'N/A')}")
                print(f"   Completion tokens: {usage.get('completion_tokens', 'N/A')}")
                print(f"   Total tokens: {usage.get('total_tokens', 'N/A')}")
                print(f"   Cost: ${best_vendor.price_per_call:.4f}")
                
            except (json.JSONDecodeError, KeyError) as e:
                print(f"   Response parsing error: {e}")
                print(f"   Raw response: {response.text[:500]}")
                
        except MachPayError as e:
            print(f"\n❌ Payment failed: {e}")
            
        except Exception as e:
            print(f"\n⚠️  API call failed: {e}")
            print("   This is expected if the vendor gateway is not running.")
            print("   Here's what the response would look like:")
            print(f"\n🤖 Mock Response:")
            print(f"   \"{MOCK_LLM_RESPONSE['choices'][0]['message']['content']}\"")
    
    print("\n" + "=" * 70)
    print("Agent execution complete!")
    print("=" * 70)


async def demo_mode(config: AgentConfig):
    """Run in demo mode with mock data."""
    
    print("\n" + "=" * 70)
    print("🎭 DEMO MODE - No live API calls")
    print("=" * 70)
    
    vendors = MOCK_VENDORS
    
    print("\n🔍 Mock Vendor Discovery:")
    for v in vendors:
        print(f"   • {v.service_name}: ${v.price_per_call:.4f}/call ({v.success_rate:.1f}% reliable)")
    
    best = select_best_vendor(vendors, config, strategy="cheapest")
    if best:
        print(f"\n🎯 Would select: {best.service_name} at ${best.price_per_call:.4f}/call")
    
    print(f"\n🤖 Mock LLM Response:")
    print(f"   \"{MOCK_LLM_RESPONSE['choices'][0]['message']['content']}\"")
    
    print("\n💡 To run with live APIs:")
    print("   1. Run: machpay init")
    print("   2. Run: machpay fund")
    print("   3. Ensure MachPay backend is running")
    print("   4. Run this script again")


if __name__ == "__main__":
    asyncio.run(run_agent())

