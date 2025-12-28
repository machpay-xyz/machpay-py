#!/usr/bin/env python3
"""
MCP Tool Example - Paid Weather API
====================================

This example demonstrates how to wrap a MachPay payment inside a function
that an LLM (like Claude, GPT-4, or other AI models) can call as a "Tool".

This pattern is essential for:
- Building autonomous agents that can pay for data
- Creating MCP (Model Context Protocol) servers with paid tools
- Integrating premium APIs into LLM workflows

The example defines a `get_premium_weather` tool that:
1. Takes a city name as input
2. Uses MachPay to pay for weather data
3. Returns structured data the LLM can use

Usage:
    python examples/mcp_tool.py

Integration with LLM frameworks:
- OpenAI Functions: Use as function definition
- Anthropic Tools: Use as tool definition  
- LangChain: Wrap as a Tool
- MCP Server: Expose via MCP protocol
"""

import asyncio
import json
import sys
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Optional

# Add parent directory to path for local development
sys.path.insert(0, str(__file__).rsplit("/", 2)[0] + "/src")

from machpay import MachPayClient, MachPayError


# =============================================================================
# Tool Definitions (OpenAI/Anthropic Format)
# =============================================================================

# Tool schema for OpenAI Function Calling
WEATHER_TOOL_OPENAI = {
    "type": "function",
    "function": {
        "name": "get_premium_weather",
        "description": "Get detailed weather data for a city. This is a paid API that provides "
                       "accurate forecasts, air quality, and historical data. Cost: $0.002 per call.",
        "parameters": {
            "type": "object",
            "properties": {
                "city": {
                    "type": "string",
                    "description": "The city name (e.g., 'San Francisco', 'London', 'Tokyo')"
                },
                "include_forecast": {
                    "type": "boolean",
                    "description": "Include 7-day forecast (adds $0.001)",
                    "default": False
                },
                "include_air_quality": {
                    "type": "boolean",
                    "description": "Include air quality index (adds $0.0005)",
                    "default": False
                }
            },
            "required": ["city"]
        }
    }
}

# Tool schema for Anthropic Claude
WEATHER_TOOL_ANTHROPIC = {
    "name": "get_premium_weather",
    "description": "Get detailed weather data for a city. This is a paid API that provides "
                   "accurate forecasts, air quality, and historical data. Cost: $0.002 per call.",
    "input_schema": {
        "type": "object",
        "properties": {
            "city": {
                "type": "string",
                "description": "The city name (e.g., 'San Francisco', 'London', 'Tokyo')"
            },
            "include_forecast": {
                "type": "boolean",
                "description": "Include 7-day forecast (adds $0.001)",
                "default": False
            },
            "include_air_quality": {
                "type": "boolean",
                "description": "Include air quality index (adds $0.0005)",
                "default": False
            }
        },
        "required": ["city"]
    }
}


# =============================================================================
# Data Models
# =============================================================================

@dataclass
class WeatherData:
    """Structured weather data returned by the tool."""
    city: str
    country: str
    temperature_celsius: float
    temperature_fahrenheit: float
    feels_like_celsius: float
    humidity_percent: int
    wind_speed_kmh: float
    wind_direction: str
    conditions: str
    uv_index: int
    timestamp: str
    
    # Optional data
    forecast: Optional[list[dict]] = None
    air_quality: Optional[dict] = None
    
    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        data = {
            "city": self.city,
            "country": self.country,
            "current": {
                "temperature": {
                    "celsius": self.temperature_celsius,
                    "fahrenheit": self.temperature_fahrenheit,
                    "feels_like_celsius": self.feels_like_celsius
                },
                "humidity_percent": self.humidity_percent,
                "wind": {
                    "speed_kmh": self.wind_speed_kmh,
                    "direction": self.wind_direction
                },
                "conditions": self.conditions,
                "uv_index": self.uv_index
            },
            "timestamp": self.timestamp
        }
        
        if self.forecast:
            data["forecast"] = self.forecast
        if self.air_quality:
            data["air_quality"] = self.air_quality
            
        return data


# =============================================================================
# Mock Weather API Response (for demo purposes)
# =============================================================================

MOCK_WEATHER_DATA = {
    "San Francisco": WeatherData(
        city="San Francisco",
        country="USA",
        temperature_celsius=18.5,
        temperature_fahrenheit=65.3,
        feels_like_celsius=17.2,
        humidity_percent=72,
        wind_speed_kmh=15.5,
        wind_direction="W",
        conditions="Partly Cloudy",
        uv_index=5,
        timestamp=datetime.utcnow().isoformat()
    ),
    "London": WeatherData(
        city="London",
        country="UK",
        temperature_celsius=12.0,
        temperature_fahrenheit=53.6,
        feels_like_celsius=10.5,
        humidity_percent=85,
        wind_speed_kmh=22.0,
        wind_direction="SW",
        conditions="Light Rain",
        uv_index=2,
        timestamp=datetime.utcnow().isoformat()
    ),
    "Tokyo": WeatherData(
        city="Tokyo",
        country="Japan",
        temperature_celsius=24.0,
        temperature_fahrenheit=75.2,
        feels_like_celsius=25.5,
        humidity_percent=65,
        wind_speed_kmh=8.0,
        wind_direction="E",
        conditions="Clear",
        uv_index=7,
        timestamp=datetime.utcnow().isoformat()
    )
}


# =============================================================================
# The Paid Tool Implementation
# =============================================================================

class PaidWeatherTool:
    """
    A paid weather tool that uses MachPay for payments.
    
    This class demonstrates the pattern for creating LLM-callable tools
    that require micropayments to access premium data.
    """
    
    # Vendor endpoint (in production, discover via client.search_vendors())
    WEATHER_API_URL = "https://weather.gateway.example.com/v1/current"
    
    # Pricing
    BASE_COST = 0.002      # $0.002 per basic request
    FORECAST_COST = 0.001  # Additional $0.001 for forecast
    AQI_COST = 0.0005      # Additional $0.0005 for air quality
    
    def __init__(self, client: MachPayClient):
        """Initialize with a MachPay client."""
        self.client = client
    
    async def get_premium_weather(
        self,
        city: str,
        include_forecast: bool = False,
        include_air_quality: bool = False
    ) -> dict[str, Any]:
        """
        Get premium weather data for a city.
        
        This function is designed to be called by an LLM as a tool.
        It handles the payment automatically via MachPay.
        
        Args:
            city: The city name to get weather for
            include_forecast: Include 7-day forecast (extra cost)
            include_air_quality: Include air quality data (extra cost)
            
        Returns:
            Dictionary with weather data that the LLM can interpret
        """
        
        # Calculate total cost
        total_cost = self.BASE_COST
        if include_forecast:
            total_cost += self.FORECAST_COST
        if include_air_quality:
            total_cost += self.AQI_COST
        
        print(f"\n🌤️  get_premium_weather called:")
        print(f"   City: {city}")
        print(f"   Include forecast: {include_forecast}")
        print(f"   Include AQI: {include_air_quality}")
        print(f"   Estimated cost: ${total_cost:.4f}")
        
        # Construct the request
        request_params = {
            "city": city,
            "include_forecast": include_forecast,
            "include_air_quality": include_air_quality
        }
        
        try:
            # Make the paid API call
            # The SDK handles 402 payment negotiation automatically
            response = await self.client.pay_and_call(
                url=self.WEATHER_API_URL,
                method="GET",
                params=request_params,
                timeout=30.0
            )
            
            if response.status_code == 200:
                data = response.json()
                print(f"   ✅ Payment successful! Data received.")
                return data
            else:
                return {
                    "error": True,
                    "message": f"API returned status {response.status_code}",
                    "city": city
                }
                
        except MachPayError as e:
            print(f"   ❌ Payment failed: {e}")
            return {
                "error": True,
                "message": f"Payment failed: {str(e)}",
                "city": city
            }
            
        except Exception as e:
            # For demo purposes, return mock data if API is unavailable
            print(f"   ⚠️  API unavailable, using mock data: {e}")
            return self._get_mock_weather(city, include_forecast, include_air_quality)
    
    def _get_mock_weather(
        self,
        city: str,
        include_forecast: bool,
        include_air_quality: bool
    ) -> dict:
        """Return mock weather data for demonstration."""
        
        # Try to find city in mock data, or create generic data
        if city in MOCK_WEATHER_DATA:
            weather = MOCK_WEATHER_DATA[city]
        else:
            weather = WeatherData(
                city=city,
                country="Unknown",
                temperature_celsius=20.0,
                temperature_fahrenheit=68.0,
                feels_like_celsius=19.0,
                humidity_percent=60,
                wind_speed_kmh=10.0,
                wind_direction="N",
                conditions="Unknown",
                uv_index=5,
                timestamp=datetime.utcnow().isoformat()
            )
        
        # Add optional data
        if include_forecast:
            weather.forecast = [
                {"day": "Tomorrow", "high_c": weather.temperature_celsius + 2, "low_c": weather.temperature_celsius - 5, "conditions": "Sunny"},
                {"day": "Day 2", "high_c": weather.temperature_celsius + 1, "low_c": weather.temperature_celsius - 4, "conditions": "Partly Cloudy"},
                {"day": "Day 3", "high_c": weather.temperature_celsius - 1, "low_c": weather.temperature_celsius - 6, "conditions": "Cloudy"},
            ]
        
        if include_air_quality:
            weather.air_quality = {
                "aqi": 42,
                "category": "Good",
                "pm25": 8.5,
                "pm10": 15.2,
                "o3": 35.0
            }
        
        return weather.to_dict()
    
    @property
    def tool_definition_openai(self) -> dict:
        """Get the OpenAI function definition for this tool."""
        return WEATHER_TOOL_OPENAI
    
    @property
    def tool_definition_anthropic(self) -> dict:
        """Get the Anthropic tool definition for this tool."""
        return WEATHER_TOOL_ANTHROPIC


# =============================================================================
# Example: Using with an LLM Framework
# =============================================================================

async def simulate_llm_tool_call():
    """
    Simulate how an LLM would call this tool.
    
    In a real application, this would be:
    - OpenAI: response.choices[0].message.tool_calls
    - Anthropic: response.content[0].input (for tool_use blocks)
    - LangChain: agent.run() with tools
    """
    
    print("=" * 70)
    print("🔧 MCP Tool Example - Paid Weather API")
    print("=" * 70)
    
    print("\n📋 Tool Definition (OpenAI format):")
    print(json.dumps(WEATHER_TOOL_OPENAI, indent=2))
    
    # Initialize the client
    try:
        client = MachPayClient.from_config()
    except Exception:
        try:
            client = MachPayClient.from_env()
        except Exception as e:
            print(f"\n⚠️  Could not initialize client: {e}")
            print("   Running with mock responses...")
            # Create a mock client context for demo
            await demo_tool_calls()
            return
    
    async with client:
        # Create the tool
        weather_tool = PaidWeatherTool(client)
        
        print("\n" + "-" * 70)
        print("Simulating LLM tool calls...")
        print("-" * 70)
        
        # Simulate LLM tool call 1: Basic weather
        print("\n📝 LLM decides to call: get_premium_weather(city='San Francisco')")
        result1 = await weather_tool.get_premium_weather(city="San Francisco")
        print(f"\n📊 Tool Result:")
        print(json.dumps(result1, indent=2))
        
        # Simulate LLM tool call 2: Weather with forecast
        print("\n📝 LLM decides to call: get_premium_weather(city='Tokyo', include_forecast=True)")
        result2 = await weather_tool.get_premium_weather(
            city="Tokyo",
            include_forecast=True
        )
        print(f"\n📊 Tool Result:")
        print(json.dumps(result2, indent=2))
        
        # Simulate LLM tool call 3: Full data
        print("\n📝 LLM decides to call: get_premium_weather(city='London', include_forecast=True, include_air_quality=True)")
        result3 = await weather_tool.get_premium_weather(
            city="London",
            include_forecast=True,
            include_air_quality=True
        )
        print(f"\n📊 Tool Result:")
        print(json.dumps(result3, indent=2))
    
    print("\n" + "=" * 70)
    print("Tool calls complete!")
    print("=" * 70)


async def demo_tool_calls():
    """Run tool demo without a real client."""
    
    print("\n" + "-" * 70)
    print("🎭 DEMO MODE - Simulating tool calls with mock data")
    print("-" * 70)
    
    # Show what the tool calls would look like
    cities = ["San Francisco", "London", "Tokyo"]
    
    for city in cities:
        print(f"\n📝 Simulated call: get_premium_weather(city='{city}')")
        
        if city in MOCK_WEATHER_DATA:
            weather = MOCK_WEATHER_DATA[city]
            print(f"   🌡️  Temperature: {weather.temperature_celsius}°C ({weather.temperature_fahrenheit}°F)")
            print(f"   💨 Wind: {weather.wind_speed_kmh} km/h {weather.wind_direction}")
            print(f"   ☁️  Conditions: {weather.conditions}")
            print(f"   💰 Cost: $0.002")
    
    print("\n" + "-" * 70)
    print("💡 Integration Example - OpenAI Functions:")
    print("-" * 70)
    
    integration_example = '''
from openai import AsyncOpenAI
from machpay import MachPayClient

async def run_agent_with_tools():
    openai = AsyncOpenAI()
    machpay = MachPayClient.from_env()
    weather_tool = PaidWeatherTool(machpay)
    
    async with machpay:
        response = await openai.chat.completions.create(
            model="gpt-4-turbo",
            messages=[{"role": "user", "content": "What's the weather in Tokyo?"}],
            tools=[weather_tool.tool_definition_openai]
        )
        
        # If the model wants to use the tool
        if response.choices[0].message.tool_calls:
            tool_call = response.choices[0].message.tool_calls[0]
            args = json.loads(tool_call.function.arguments)
            
            # Execute the paid tool call
            result = await weather_tool.get_premium_weather(**args)
            
            # Continue conversation with tool result
            ...
'''
    print(integration_example)
    
    print("\n" + "=" * 70)
    print("Demo complete!")
    print("=" * 70)


# =============================================================================
# LangChain Integration Example (commented for reference)
# =============================================================================

"""
# Example: Using with LangChain

from langchain.tools import StructuredTool
from langchain.agents import AgentExecutor, create_openai_functions_agent
from machpay import MachPayClient

# Create the MachPay-powered tool
machpay_client = MachPayClient.from_env()
weather_tool = PaidWeatherTool(machpay_client)

# Wrap as LangChain tool
langchain_weather_tool = StructuredTool.from_function(
    func=weather_tool.get_premium_weather,
    name="get_premium_weather",
    description="Get detailed weather data for a city. Cost: $0.002 per call.",
    args_schema=WeatherInput  # Pydantic model matching the parameters
)

# Use in an agent
agent = create_openai_functions_agent(llm, [langchain_weather_tool], prompt)
executor = AgentExecutor(agent=agent, tools=[langchain_weather_tool])

# Run
result = await executor.ainvoke({"input": "What's the weather in Paris?"})
"""


# =============================================================================
# Entry Point
# =============================================================================

if __name__ == "__main__":
    asyncio.run(simulate_llm_tool_call())

