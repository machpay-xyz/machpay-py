<p align="center">
  <img src="https://machpay.xyz/logo.svg" alt="MachPay Logo" width="120" height="120">
</p>

<h1 align="center">MachPay Agent SDK</h1>

<p align="center">
  <strong>Enable your AI Agents to pay for API services, track spending, and emit telemetry with a single line of code.</strong>
</p>

<p align="center">
  <a href="https://pypi.org/project/machpay/"><img src="https://img.shields.io/pypi/v/machpay?color=blue&label=PyPI" alt="PyPI version"></a>
  <a href="https://github.com/machpay-xyz/machpay-py/actions"><img src="https://img.shields.io/github/actions/workflow/status/machpay-xyz/machpay-py/ci.yml?branch=main&label=Build" alt="Build Status"></a>
  <a href="https://opensource.org/licenses/MIT"><img src="https://img.shields.io/badge/License-MIT-green.svg" alt="License: MIT"></a>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/python-3.10+-blue.svg" alt="Python 3.10+"></a>
  <a href="https://docs.machpay.xyz/sdk/python"><img src="https://img.shields.io/badge/docs-machpay.xyz-blueviolet" alt="Documentation"></a>
</p>

<p align="center">
  <a href="#installation">Installation</a> •
  <a href="#quickstart">Quickstart</a> •
  <a href="#cli-usage">CLI</a> •
  <a href="#configuration">Configuration</a> •
  <a href="#examples">Examples</a> •
  <a href="#documentation">Docs</a>
</p>

---

## Why MachPay?

MachPay enables **autonomous AI agents** to pay for API services using Solana micropayments. No credit cards, no subscriptions—just instant, programmatic payments.

- 🔐 **x402 Payment Protocol** — Automatic HTTP 402 payment negotiation
- 📊 **Real-time Telemetry** — Track spending, latency, and success rates
- 🔍 **Vendor Discovery** — Find and compare API providers
- 💰 **Balance Management** — Monitor solvency and set spending limits
- ⚡ **Async-First** — Built for high-performance agent workloads

---

## Installation

### Using pip

```bash
pip install machpay
```

### Using Poetry

```bash
poetry add machpay
```

### From Source

```bash
git clone https://github.com/machpay-xyz/machpay-py.git
cd machpay-py
pip install -e .
```

---

## Quickstart

Get your agent making paid API calls in under 2 minutes.

### Initialize the Client

```python
from machpay import MachPayClient

# Option 1: From environment variables
client = MachPayClient.from_env()

# Option 2: From config file (~/.config/machpay/)
client = MachPayClient.from_config()

# Option 3: Direct initialization
client = MachPayClient(
    agent_secret="your-64-byte-keypair-base58",
    network="devnet",
    receiver_url="https://telemetry.machpay.xyz"
)
```

### Make a Paid API Call

```python
import asyncio
from machpay import MachPayClient

async def main():
    async with MachPayClient.from_env() as client:
        # The SDK handles 402 payment negotiation automatically
        response = await client.pay_and_call(
            url="https://gateway.example.com/v1/chat",
            method="POST",
            json={
                "model": "gpt-4",
                "messages": [{"role": "user", "content": "Hello, world!"}]
            }
        )
        
        print(response.json())

asyncio.run(main())
```

### Check Your Balance

```python
async with MachPayClient.from_env() as client:
    wallet = await client.get_wallet_balance()
    
    print(f"Wallet: {wallet.wallet_address}")
    print(f"SOL:    {wallet.sol_balance:.4f}")
    print(f"USDC:   ${wallet.usdc_balance:.2f}")
    
    if wallet.is_low_usdc:
        print("⚠️  Low balance warning!")
```

---

## CLI Usage

The MachPay CLI helps you manage your agent identity and discover vendors.

### Initialize a New Agent

Generate a new keypair and create the configuration file:

```bash
machpay init
```

```
🔑 Generated new agent keypair
   Public Key: mp_pk_7xKp...3nQm
   Config: ~/.config/machpay/config.toml
   Keypair: ~/.config/machpay/keypair.json

💡 Next steps:
   1. Fund your agent: machpay fund
   2. Link to console: machpay link
```

### Check Your Balance

View your agent's current wallet balance:

```bash
machpay balance
```

```
╭─────────────────────────────────────────────────────╮
│                  💰 Wallet Balance                  │
├─────────────────────────────────────────────────────┤
│  Wallet   7xKpR2...3nQm                             │
│                                                     │
│  SOL      0.0500 SOL                                │
│  USDC     $25.00 USDC                               │
╰─────────────────────────────────────────────────────╯
```

### Search for Vendors

Discover API vendors in the MachPay network:

```bash
machpay search "llm"
```

```
Searching for vendors matching 'llm'...

Found 3 Vendor(s)
╭────┬─────────────────────┬────────────┬─────────────┬──────────╮
│ ID │ Service Name        │ Price/Call │ Reliability │ Requests │
├────┼─────────────────────┼────────────┼─────────────┼──────────┤
│ 1  │ GPT-4 Gateway       │ $0.0050    │ 99.2%       │ 1,234    │
│ 2  │ Claude Gateway      │ $0.0035    │ 98.7%       │ 892      │
│ 3  │ Llama-3 Gateway     │ $0.0010    │ 97.5%       │ 2,456    │
╰────┴─────────────────────┴────────────┴─────────────┴──────────╯

Use vendor ID to configure payments in your agent code.
```

### Show Agent Identity

Display your agent's public key and configuration:

```bash
machpay whoami
```

```
╭─────────────────────────────────────────────────────╮
│                    🤖 Agent Info                    │
├─────────────────────────────────────────────────────┤
│  Public Key   mp_pk_7xKpR2nM...Q3nQm                │
│  Network      devnet                                │
│  Config       ~/.config/machpay/config.toml         │
│  Linked       ✓ Yes (user@example.com)              │
╰─────────────────────────────────────────────────────╯
```

### Link to MachPay Console

Connect your agent to the web dashboard:

```bash
machpay link
```

```
🔗 Linking agent to MachPay Console...
   Code: AF3K9P
   
   Enter this code at: https://console.machpay.xyz/link
   Code expires in 10 minutes.
```

### All CLI Commands

| Command | Description |
|---------|-------------|
| `machpay init` | Initialize a new agent keypair |
| `machpay whoami` | Show agent public key and config |
| `machpay balance` | Check wallet balance (SOL + USDC) |
| `machpay search <query>` | Search for API vendors |
| `machpay link` | Link agent to MachPay Console |
| `machpay fund` | Request devnet tokens (devnet only) |
| `machpay --help` | Show all available commands |

---

## Configuration

### Environment Variables

Configure the SDK using environment variables:

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `MACHPAY_AGENT_SECRET` | Yes* | — | Base58-encoded 64-byte Ed25519 keypair |
| `MACHPAY_NETWORK` | No | `devnet` | Solana network (`devnet`, `mainnet-beta`) |
| `MACHPAY_RPC_URL` | No | Auto | Solana RPC endpoint URL |
| `MACHPAY_RECEIVER_URL` | No | `https://telemetry.machpay.xyz` | Telemetry receiver endpoint |
| `MACHPAY_API_URL` | No | `https://api.machpay.xyz` | MachPay API for vendor discovery |
| `MACHPAY_TELEMETRY_ENABLED` | No | `true` | Enable/disable telemetry emission |

*Not required if using `machpay init` and `from_config()`.

### Example `.env` File

```bash
# Agent Identity
MACHPAY_AGENT_SECRET='base58-encoded-64-byte-keypair'

# Network Configuration
MACHPAY_NETWORK='devnet'
MACHPAY_RPC_URL='https://api.devnet.solana.com'

# Telemetry
MACHPAY_RECEIVER_URL='https://telemetry.machpay.xyz'
MACHPAY_TELEMETRY_ENABLED='true'
```

### Config File

When using `machpay init`, configuration is stored in `~/.config/machpay/config.toml`:

```toml
[agent]
network = "devnet"
keypair_path = "~/.config/machpay/keypair.json"

[telemetry]
enabled = true
receiver_url = "https://telemetry.machpay.xyz"
emit_interval_seconds = 60

[api]
url = "https://api.machpay.xyz"
timeout_seconds = 30
```

---

## Examples

### Basic Payment Flow

```python
import asyncio
from machpay import MachPayClient

async def call_llm_gateway():
    async with MachPayClient.from_env() as client:
        # Check balance before making calls
        wallet = await client.get_wallet_balance()
        if wallet.usdc_balance < 1.0:
            raise Exception("Insufficient balance")
        
        # Make a paid API call
        response = await client.pay_and_call(
            url="https://llm.gateway.xyz/v1/chat/completions",
            method="POST",
            json={
                "model": "gpt-4",
                "messages": [
                    {"role": "system", "content": "You are a helpful assistant."},
                    {"role": "user", "content": "What is MachPay?"}
                ],
                "max_tokens": 150
            }
        )
        
        return response.json()

result = asyncio.run(call_llm_gateway())
print(result["choices"][0]["message"]["content"])
```

### Vendor Discovery

```python
import asyncio
from machpay import MachPayClient

async def find_cheapest_llm():
    async with MachPayClient.from_env() as client:
        vendors = await client.search_vendors("llm", limit=10)
        
        # Sort by price
        vendors.sort(key=lambda v: v.price_per_call)
        
        cheapest = vendors[0]
        print(f"Cheapest LLM: {cheapest.service_name}")
        print(f"Price: ${cheapest.price_per_call:.4f}/call")
        print(f"Reliability: {cheapest.success_rate:.1f}%")
        
        return cheapest.base_url

asyncio.run(find_cheapest_llm())
```

### Marketplace Discovery (Advanced)

The MachPay Marketplace provides advanced vendor discovery with real-time metrics:

```python
import asyncio
from machpay import MachPayClient

async def discover_vendors():
    async with MachPayClient.from_env() as client:
        # Search for weather APIs with high uptime
        results = await client.discovery.search(
            query="weather forecast",
            categories=["weather"],
            min_uptime=99.5,
            sort_by="rating"
        )
        
        print(f"Found {results.total} vendors")
        
        for vendor in results.vendors:
            print(f"\n{vendor.name}")
            print(f"  Category: {vendor.category}")
            print(f"  Price: ${vendor.pricing.price_usd}/request")
            print(f"  Uptime: {vendor.metrics.uptime_pct}%")
            print(f"  Rating: {vendor.metrics.rating_score}/5")
            print(f"  Latency: {vendor.metrics.avg_latency_ms}ms")
            print(f"  Gateway: {vendor.gateway_url()}")
        
        # Get featured vendors
        featured = await client.discovery.get_featured(limit=5)
        
        # Get vendor by ID or slug
        vendor = await client.discovery.get_vendor("openweather-pro")
        
        # Get all categories
        categories = await client.discovery.get_categories()
        for cat in categories:
            print(f"{cat.category}: {cat.count} vendors")
        
        # Find the cheapest vendor
        cheapest = results.cheapest(1)[0]
        print(f"Cheapest: {cheapest.name} at ${cheapest.best_price()}/req")
        
        # Find the fastest vendor
        fastest = results.fastest(1)[0]
        print(f"Fastest: {fastest.name} at {fastest.metrics.avg_latency_ms}ms")

asyncio.run(discover_vendors())
```

### Smart Vendor Selection

Programmatically select the best vendor for your use case:

```python
import asyncio
from machpay import MachPayClient

async def smart_selection():
    async with MachPayClient.from_env() as client:
        # Search with strict requirements
        results = await client.discovery.search(
            query="LLM API",
            min_uptime=99.9,
            min_rating=4.5,
            max_latency=100,
            sort_by="popular"
        )
        
        if not results.vendors:
            raise Exception("No vendors match requirements")
        
        # Select best vendor
        best = results.vendors[0]
        
        print(f"Selected: {best.name}")
        print(f"  Gateway: {best.gateway_url()}")
        print(f"  Uptime: {best.metrics.uptime_pct}%")
        print(f"  Price: ${best.pricing.price_usd}/req")
        
        # Make a call through the vendor
        response = await client.pay_and_call(
            url=f"{best.gateway_url()}/completions",
            method="POST",
            json={"prompt": "Hello, world!"}
        )
        
        return response.json()

asyncio.run(smart_selection())
```

### With Telemetry Tracking

```python
import asyncio
from machpay import MachPayClient

async def agent_loop():
    async with MachPayClient.from_env() as client:
        # Telemetry is automatically emitted in the background
        
        for i in range(10):
            response = await client.pay_and_call(
                url="https://api.gateway.xyz/v1/process",
                method="POST",
                json={"task": f"Task {i}"}
            )
            
            print(f"Task {i}: {response.status_code}")
            await asyncio.sleep(1)
        
        # Final telemetry flush happens on context exit

asyncio.run(agent_loop())
```

### Error Handling

```python
import asyncio
from machpay import MachPayClient, MachPayError, InsufficientBalanceError

async def safe_payment():
    async with MachPayClient.from_env() as client:
        try:
            response = await client.pay_and_call(
                url="https://api.gateway.xyz/v1/expensive",
                method="POST",
                json={"data": "payload"}
            )
            return response.json()
            
        except InsufficientBalanceError as e:
            print(f"Not enough funds: {e.required} USDC needed")
            
        except MachPayError as e:
            print(f"Payment failed: {e}")

asyncio.run(safe_payment())
```

---

## API Reference

### MachPayClient

| Method | Description |
|--------|-------------|
| `from_env()` | Create client from environment variables |
| `from_config()` | Create client from config file |
| `get_wallet_balance()` | Get SOL and USDC balances |
| `get_balance_lamports()` | Get SOL balance in lamports |
| `pay_and_call(url, method, **kwargs)` | Make a paid HTTP request |
| `search_vendors(query, limit)` | Search for API vendors |

### WalletBalance

| Property | Type | Description |
|----------|------|-------------|
| `wallet_address` | `str` | Agent's Solana wallet address |
| `sol_balance` | `float` | SOL balance |
| `sol_lamports` | `int` | SOL balance in lamports |
| `usdc_balance` | `float` | USDC balance |
| `usdc_atomic` | `int` | USDC balance in atomic units |
| `is_low_sol` | `bool` | True if SOL below threshold |
| `is_low_usdc` | `bool` | True if USDC below threshold |

### VendorSearchResult

| Property | Type | Description |
|----------|------|-------------|
| `vendor_id` | `int` | Unique vendor identifier |
| `service_name` | `str` | Human-readable service name |
| `base_url` | `str` | Gateway base URL |
| `price_per_call` | `float` | Cost per API call in USDC |
| `success_rate` | `float` | Historical success rate (%) |
| `total_requests` | `int` | Total requests served |

### DiscoveryClient

| Method | Description |
|--------|-------------|
| `search(query, **filters)` | Search vendors with filters |
| `get_featured(limit)` | Get featured vendors |
| `get_vendor(id_or_slug)` | Get vendor by ID or slug |
| `get_vendor_health(id, limit)` | Get health check history |
| `get_categories()` | Get all categories with counts |
| `get_vendors_by_category(cat)` | Get vendors in category |
| `quick_search(query, limit)` | Fast autocomplete search |
| `find_best_vendor(query)` | Find top-rated vendor |
| `find_cheapest_vendor(query)` | Find lowest-priced vendor |
| `find_fastest_vendor(query)` | Find lowest-latency vendor |

### VendorInfo

| Property | Type | Description |
|----------|------|-------------|
| `id` | `int` | Unique vendor identifier |
| `app_id` | `str` | MachPay app ID (mp_app_xxx) |
| `slug` | `str` | URL-friendly identifier |
| `name` | `str` | Human-readable name |
| `description` | `str` | Service description |
| `category` | `str` | Service category |
| `is_verified` | `bool` | Verified by MachPay |
| `pricing` | `VendorPricing` | Pricing information |
| `metrics` | `VendorMetrics` | Performance metrics |
| `gateway_url()` | method | Get MachPay gateway URL |
| `best_price()` | method | Get lowest endpoint price |

### VendorMetrics

| Property | Type | Description |
|----------|------|-------------|
| `uptime_pct` | `float` | Uptime percentage (0-100) |
| `avg_latency_ms` | `int` | Average latency in ms |
| `rating_score` | `float` | Rating (0-5) |
| `success_rate` | `float` | Success rate (0-100) |
| `unique_agents` | `int` | Number of agent users |
| `total_requests` | `int` | Lifetime request count |

### SearchResult

| Property | Type | Description |
|----------|------|-------------|
| `vendors` | `List[VendorInfo]` | Matching vendors |
| `total` | `int` | Total matches |
| `has_more` | `bool` | More results available |
| `top_by_rating(n)` | method | Get top N by rating |
| `top_by_uptime(n)` | method | Get top N by uptime |
| `cheapest(n)` | method | Get N cheapest |
| `fastest(n)` | method | Get N fastest |

---

## Documentation

- 📖 [Full Documentation](https://docs.machpay.xyz/sdk/python)
- 📚 [API Reference](https://docs.machpay.xyz/sdk/python/api)
- 🎯 [Examples](./examples)
- 💬 [Discord Community](https://discord.gg/machpay)
- 🐦 [Twitter](https://twitter.com/machpay_xyz)

---

## Development

```bash
# Clone the repository
git clone https://github.com/machpay-xyz/machpay-py.git
cd machpay-py

# Install with dev dependencies
pip install -e ".[dev]"

# Run tests
pytest -v

# Type checking
mypy src/

# Lint & format
ruff check src/
ruff format src/

# Build documentation
cd docs && make html
```

---

## Contributing

We welcome contributions! Please see our [Contributing Guide](CONTRIBUTING.md) for details.

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

---

## License

MIT License — see [LICENSE](LICENSE) for details.

---

<p align="center">
  Built with ❤️ by the <a href="https://machpay.xyz">MachPay</a> team
</p>
