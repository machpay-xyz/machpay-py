# MachPay SDK Examples

This directory contains working examples demonstrating common MachPay use cases.

## Examples

| Example | Description |
|---------|-------------|
| [simple_payment.py](./simple_payment.py) | Basic payment flow - initialize, pay, get response |
| [openai_agent.py](./openai_agent.py) | Autonomous agent using paid LLM APIs |
| [mcp_tool.py](./mcp_tool.py) | LLM tool/function with micropayments |

## Prerequisites

1. **Install the SDK:**
   ```bash
   pip install machpay
   ```

2. **Initialize your agent:**
   ```bash
   machpay init
   ```

3. **Fund your agent (devnet):**
   ```bash
   machpay fund
   ```

## Running Examples

```bash
# Simple payment
python examples/simple_payment.py

# OpenAI agent simulation
python examples/openai_agent.py

# MCP tool example
python examples/mcp_tool.py
```

## Example Details

### simple_payment.py

The most basic example showing:
- Client initialization (`from_env()` or `from_config()`)
- Balance checking (`get_wallet_balance()`)
- Making a paid API call (`pay_and_call()`)
- Handling responses and errors

```python
async with MachPayClient.from_env() as client:
    response = await client.pay_and_call(
        url="https://gateway.example.com/api",
        method="POST",
        json={"data": "payload"}
    )
```

### openai_agent.py

Demonstrates an autonomous agent workflow:
1. Search for LLM vendors (`search_vendors()`)
2. Select the cheapest or most reliable vendor
3. Make a paid request to that vendor
4. Process the LLM response

Great for understanding how agents can dynamically discover and use APIs.

### mcp_tool.py

Shows how to create LLM-callable tools with payments:
- Tool schema definitions (OpenAI & Anthropic formats)
- Wrapping MachPay in a tool function
- Cost calculation and payment handling
- Integration patterns for LangChain, OpenAI Functions, etc.

Perfect for building MCP servers or AI agents with paid capabilities.

## Need Help?

- 📖 [Full Documentation](https://docs.machpay.xyz/sdk/python)
- 💬 [Discord Community](https://discord.gg/machpay)
- 🐛 [GitHub Issues](https://github.com/machpay-xyz/machpay-py/issues)

