# MachPay Python SDK

> Official Python SDK for AI Agents to use MachPay micropayments.

[![PyPI version](https://badge.fury.io/py/machpay.svg)](https://pypi.org/project/machpay/)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

## Features

- 🔐 **x402 Payment Negotiation** - Automatic handling of HTTP 402 payment flows
- 📊 **Telemetry Emission** - Send agent metrics to MachPay Receiver
- 🔍 **Vendor Discovery** - Search and discover API vendors via MCP
- 💰 **Balance Tracking** - Monitor agent solvency and runway
- ⚡ **Async-First** - Built for high-performance async applications

## Installation

```bash
pip install machpay
```

## Quick Start

```python
import asyncio
from machpay import MachPayClient

async def main():
    # Initialize from environment variables
    async with MachPayClient.from_env() as client:
        # Check balance
        balance = await client.get_balance()
        print(f"Balance: ${balance.usdc:.2f} USDC")
        
        # Make a paid API call (402 negotiation handled automatically)
        response = await client.pay_and_call(
            url="https://gateway.vendor.xyz/v1/chat",
            method="POST",
            json={
                "model": "gpt-4",
                "messages": [{"role": "user", "content": "Hello!"}]
            }
        )
        
        print(response.json())

asyncio.run(main())
```

## Configuration

Set these environment variables:

```bash
export MACHPAY_AGENT_SECRET='[...64-byte-keypair...]'
export MACHPAY_NETWORK='devnet'  # or 'mainnet-beta'
export MACHPAY_RPC_URL='https://api.devnet.solana.com'
export MACHPAY_RECEIVER_URL='https://telemetry.machpay.xyz'
```

Or use the CLI to generate a keypair:

```bash
machpay init
machpay link  # Connect to MachPay Console
machpay balance
```

## Documentation

- [Full Documentation](https://docs.machpay.xyz/sdk/python)
- [API Reference](https://docs.machpay.xyz/sdk/python/api)
- [Examples](./examples)

## Development

```bash
# Clone the repository
git clone https://github.com/machpay/machpay-py.git
cd machpay-py

# Install in development mode
pip install -e ".[dev]"

# Run tests
pytest

# Lint & format
ruff check src/
ruff format src/
```

## License

MIT License - see [LICENSE](LICENSE) for details.


