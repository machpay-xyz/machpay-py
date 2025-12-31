"""
Unit tests for the MachPay Discovery module.

Tests cover:
- Dataclass parsing from API responses
- SearchResult helper methods
- DiscoveryClient HTTP interactions (mocked)
- Error handling
"""

import pytest
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

from machpay.discovery import (
    CategoryInfo,
    DiscoveryClient,
    HealthCheck,
    QuickSearchResult,
    SearchResult,
    VendorEndpoint,
    VendorInfo,
    VendorMetrics,
    VendorPricing,
)
from machpay.exceptions import DiscoveryError, VendorNotFoundError


# =============================================================================
# Fixtures - Sample API Responses
# =============================================================================

@pytest.fixture
def sample_vendor_dict():
    """Sample vendor data as returned by the API (camelCase)."""
    return {
        "id": 123,
        "appId": "mp_app_xyz123",
        "slug": "openweather-pro",
        "serviceName": "OpenWeather Pro",
        "description": "Professional weather data API",
        "category": "weather",
        "logoUrl": "https://example.com/logo.png",
        "websiteUrl": "https://openweather.example.com",
        "isVerified": True,
        "tags": ["enterprise", "weather", "forecast"],
        "baseUrl": "https://api.openweather.example.com",
        "pricing": {
            "model": "per_request",
            "priceUsd": 0.001,
            "currency": "USDC",
            "rateLimit": 1000,
            "timeoutMs": 30000,
        },
        "metrics": {
            "uptimePct": 99.95,
            "avgLatencyMs": 45,
            "p95LatencyMs": 120,
            "p99LatencyMs": 250,
            "ratingScore": 4.8,
            "totalRequests": 1500000,
            "successRate": 99.8,
            "uniqueAgents": 342,
            "lastRequestAt": "2024-01-15T10:30:00Z",
        },
        "endpoints": [
            {
                "path": "/current",
                "method": "GET",
                "name": "Current Weather",
                "description": "Get current weather for a location",
                "priceUsd": 0.0005,
            },
            {
                "path": "/forecast",
                "method": "GET",
                "name": "Weather Forecast",
                "description": "Get 7-day forecast",
                "priceUsd": 0.002,
            },
        ],
    }


@pytest.fixture
def sample_search_response(sample_vendor_dict):
    """Sample search API response."""
    return {
        "vendors": [sample_vendor_dict],
        "total": 1,
        "limit": 20,
        "offset": 0,
        "hasMore": False,
        "categories": [
            {"category": "weather", "count": 5},
            {"category": "ai", "count": 12},
        ],
    }


@pytest.fixture
def sample_categories_response():
    """Sample categories API response."""
    return {
        "categories": [
            {"category": "ai", "count": 25},
            {"category": "weather", "count": 8},
            {"category": "data", "count": 15},
            {"category": "finance", "count": 10},
        ]
    }


@pytest.fixture
def sample_health_checks():
    """Sample health check history."""
    return {
        "checks": [
            {
                "id": 1001,
                "vendorId": 123,
                "isHealthy": True,
                "responseTimeMs": 42,
                "statusCode": 200,
                "checkedAt": "2024-01-15T10:30:00Z",
            },
            {
                "id": 1002,
                "vendorId": 123,
                "isHealthy": False,
                "responseTimeMs": 5000,
                "statusCode": 503,
                "error": "Service unavailable",
                "checkedAt": "2024-01-15T10:25:00Z",
            },
        ]
    }


# =============================================================================
# VendorMetrics Tests
# =============================================================================

class TestVendorMetrics:
    """Tests for VendorMetrics dataclass."""
    
    def test_from_dict_camel_case(self):
        """Test parsing from camelCase API response."""
        data = {
            "uptimePct": 99.95,
            "avgLatencyMs": 45,
            "p95LatencyMs": 120,
            "p99LatencyMs": 250,
            "ratingScore": 4.8,
            "totalRequests": 1500000,
            "successRate": 99.8,
            "uniqueAgents": 342,
            "lastRequestAt": "2024-01-15T10:30:00Z",
        }
        
        metrics = VendorMetrics.from_dict(data)
        
        assert metrics.uptime_pct == 99.95
        assert metrics.avg_latency_ms == 45
        assert metrics.p95_latency_ms == 120
        assert metrics.p99_latency_ms == 250
        assert metrics.rating_score == 4.8
        assert metrics.total_requests == 1500000
        assert metrics.success_rate == 99.8
        assert metrics.unique_agents == 342
        assert metrics.last_request_at is not None
    
    def test_from_dict_snake_case(self):
        """Test parsing from snake_case internal format."""
        data = {
            "uptime_pct": 99.5,
            "avg_latency_ms": 50,
            "rating_score": 4.5,
        }
        
        metrics = VendorMetrics.from_dict(data)
        
        assert metrics.uptime_pct == 99.5
        assert metrics.avg_latency_ms == 50
        assert metrics.rating_score == 4.5
    
    def test_from_dict_defaults(self):
        """Test default values for missing fields."""
        metrics = VendorMetrics.from_dict({})
        
        assert metrics.uptime_pct == 100.0
        assert metrics.avg_latency_ms == 0
        assert metrics.rating_score == 5.0
        assert metrics.last_request_at is None
    
    def test_to_dict(self):
        """Test serialization to dictionary."""
        metrics = VendorMetrics(
            uptime_pct=99.9,
            avg_latency_ms=50,
            rating_score=4.5,
        )
        
        data = metrics.to_dict()
        
        assert data["uptime_pct"] == 99.9
        assert data["avg_latency_ms"] == 50
        assert data["rating_score"] == 4.5


# =============================================================================
# VendorPricing Tests
# =============================================================================

class TestVendorPricing:
    """Tests for VendorPricing dataclass."""
    
    def test_from_dict(self):
        """Test parsing from API response."""
        data = {
            "model": "per_request",
            "priceUsd": 0.001,
            "currency": "USDC",
            "rateLimit": 1000,
            "timeoutMs": 30000,
        }
        
        pricing = VendorPricing.from_dict(data)
        
        assert pricing.model == "per_request"
        assert pricing.price_usd == 0.001
        assert pricing.currency == "USDC"
        assert pricing.rate_limit == 1000
        assert pricing.timeout_ms == 30000
    
    def test_from_dict_defaults(self):
        """Test default values."""
        pricing = VendorPricing.from_dict({})
        
        assert pricing.model == "per_request"
        assert pricing.price_usd == 0.001
        assert pricing.currency == "USDC"
        assert pricing.rate_limit is None


# =============================================================================
# VendorInfo Tests
# =============================================================================

class TestVendorInfo:
    """Tests for VendorInfo dataclass."""
    
    def test_from_dict_full(self, sample_vendor_dict):
        """Test parsing a complete vendor response."""
        vendor = VendorInfo.from_dict(sample_vendor_dict)
        
        assert vendor.id == 123
        assert vendor.app_id == "mp_app_xyz123"
        assert vendor.slug == "openweather-pro"
        assert vendor.name == "OpenWeather Pro"
        assert vendor.description == "Professional weather data API"
        assert vendor.category == "weather"
        assert vendor.is_verified is True
        assert len(vendor.tags) == 3
        assert "enterprise" in vendor.tags
        
        # Nested objects
        assert vendor.pricing.price_usd == 0.001
        assert vendor.metrics.uptime_pct == 99.95
        assert len(vendor.endpoints) == 2
    
    def test_from_dict_flat_fields(self):
        """Test parsing when nested objects are flattened."""
        data = {
            "id": 1,
            "serviceName": "Test API",
            "category": "test",
            "defaultPriceUsd": 0.005,
            "uptimePct": 98.5,
            "avgLatencyMs": 100,
            "ratingScore": 4.0,
        }
        
        vendor = VendorInfo.from_dict(data)
        
        assert vendor.name == "Test API"
        assert vendor.pricing.price_usd == 0.005
        assert vendor.metrics.uptime_pct == 98.5
    
    def test_gateway_url(self, sample_vendor_dict):
        """Test gateway URL generation."""
        vendor = VendorInfo.from_dict(sample_vendor_dict)
        
        url = vendor.gateway_url()
        
        assert url == "https://gateway.machpay.xyz/v/mp_app_xyz123"
    
    def test_best_price_from_endpoints(self, sample_vendor_dict):
        """Test best_price returns lowest endpoint price."""
        vendor = VendorInfo.from_dict(sample_vendor_dict)
        
        # Endpoints have prices 0.0005 and 0.002
        assert vendor.best_price() == 0.0005
    
    def test_best_price_fallback_to_default(self):
        """Test best_price returns default when no endpoint prices."""
        data = {
            "id": 1,
            "serviceName": "Test",
            "category": "test",
            "pricing": {"priceUsd": 0.01},
            "endpoints": [
                {"path": "/test", "method": "GET", "name": "Test"},
            ],
        }
        
        vendor = VendorInfo.from_dict(data)
        
        assert vendor.best_price() == 0.01
    
    def test_to_dict(self, sample_vendor_dict):
        """Test serialization to dictionary."""
        vendor = VendorInfo.from_dict(sample_vendor_dict)
        
        data = vendor.to_dict()
        
        assert data["id"] == 123
        assert data["name"] == "OpenWeather Pro"
        assert "gateway_url" in data
        assert "pricing" in data
        assert "metrics" in data


# =============================================================================
# SearchResult Tests
# =============================================================================

class TestSearchResult:
    """Tests for SearchResult dataclass and helper methods."""
    
    @pytest.fixture
    def multi_vendor_result(self):
        """Create SearchResult with multiple vendors for sorting tests."""
        vendors = [
            VendorInfo(
                id=1, app_id="mp_1", slug="v1", name="Vendor 1",
                description="", category="test",
                pricing=VendorPricing(price_usd=0.01),
                metrics=VendorMetrics(uptime_pct=99.0, avg_latency_ms=50, rating_score=4.5),
            ),
            VendorInfo(
                id=2, app_id="mp_2", slug="v2", name="Vendor 2",
                description="", category="test",
                pricing=VendorPricing(price_usd=0.005),
                metrics=VendorMetrics(uptime_pct=99.9, avg_latency_ms=30, rating_score=4.0),
            ),
            VendorInfo(
                id=3, app_id="mp_3", slug="v3", name="Vendor 3",
                description="", category="test",
                pricing=VendorPricing(price_usd=0.02),
                metrics=VendorMetrics(uptime_pct=98.0, avg_latency_ms=20, rating_score=4.8),
            ),
        ]
        return SearchResult(vendors=vendors, total=3)
    
    def test_from_dict(self, sample_search_response):
        """Test parsing search response."""
        result = SearchResult.from_dict(sample_search_response)
        
        assert len(result.vendors) == 1
        assert result.total == 1
        assert result.limit == 20
        assert result.offset == 0
        assert result.has_more is False
        assert len(result.categories) == 2
    
    def test_top_by_rating(self, multi_vendor_result):
        """Test getting top vendors by rating."""
        top = multi_vendor_result.top_by_rating(2)
        
        assert len(top) == 2
        assert top[0].name == "Vendor 3"  # rating 4.8
        assert top[1].name == "Vendor 1"  # rating 4.5
    
    def test_top_by_uptime(self, multi_vendor_result):
        """Test getting top vendors by uptime."""
        top = multi_vendor_result.top_by_uptime(2)
        
        assert len(top) == 2
        assert top[0].name == "Vendor 2"  # 99.9%
        assert top[1].name == "Vendor 1"  # 99.0%
    
    def test_cheapest(self, multi_vendor_result):
        """Test getting cheapest vendors."""
        cheap = multi_vendor_result.cheapest(2)
        
        assert len(cheap) == 2
        assert cheap[0].name == "Vendor 2"  # $0.005
        assert cheap[1].name == "Vendor 1"  # $0.01
    
    def test_fastest(self, multi_vendor_result):
        """Test getting fastest vendors."""
        fast = multi_vendor_result.fastest(2)
        
        assert len(fast) == 2
        assert fast[0].name == "Vendor 3"  # 20ms
        assert fast[1].name == "Vendor 2"  # 30ms
    
    def test_iteration(self, multi_vendor_result):
        """Test iterating over SearchResult."""
        names = [v.name for v in multi_vendor_result]
        assert len(names) == 3
    
    def test_len(self, multi_vendor_result):
        """Test len() on SearchResult."""
        assert len(multi_vendor_result) == 3


# =============================================================================
# DiscoveryClient Tests
# =============================================================================

class TestDiscoveryClient:
    """Tests for DiscoveryClient HTTP interactions."""
    
    @pytest.fixture
    def mock_client(self):
        """Create a DiscoveryClient with a mocked HTTP client."""
        client = DiscoveryClient(
            base_url="https://api.test.xyz",
            timeout=10.0,
        )
        client._http = AsyncMock(spec=httpx.AsyncClient)
        return client
    
    @pytest.mark.asyncio
    async def test_search(self, mock_client, sample_search_response):
        """Test search method."""
        # Mock response
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = sample_search_response
        mock_client._http.request = AsyncMock(return_value=mock_response)
        
        result = await mock_client.search(
            query="weather",
            categories=["weather"],
            min_uptime=99.0,
        )
        
        assert len(result.vendors) == 1
        assert result.vendors[0].name == "OpenWeather Pro"
        
        # Verify request was made correctly
        mock_client._http.request.assert_called_once()
        call_kwargs = mock_client._http.request.call_args.kwargs
        assert call_kwargs["method"] == "GET"
        assert "weather" in call_kwargs["params"]["q"]
    
    @pytest.mark.asyncio
    async def test_get_featured(self, mock_client, sample_vendor_dict):
        """Test get_featured method."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"vendors": [sample_vendor_dict]}
        mock_client._http.request = AsyncMock(return_value=mock_response)
        
        vendors = await mock_client.get_featured(limit=5)
        
        assert len(vendors) == 1
        assert vendors[0].name == "OpenWeather Pro"
    
    @pytest.mark.asyncio
    async def test_get_vendor(self, mock_client, sample_vendor_dict):
        """Test get_vendor method."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = sample_vendor_dict
        mock_client._http.request = AsyncMock(return_value=mock_response)
        
        vendor = await mock_client.get_vendor("openweather-pro")
        
        assert vendor.slug == "openweather-pro"
        assert vendor.name == "OpenWeather Pro"
    
    @pytest.mark.asyncio
    async def test_get_vendor_not_found(self, mock_client):
        """Test get_vendor raises VendorNotFoundError on 404."""
        mock_response = MagicMock()
        mock_response.status_code = 404
        mock_client._http.request = AsyncMock(return_value=mock_response)
        
        with pytest.raises(VendorNotFoundError):
            await mock_client.get_vendor("nonexistent")
    
    @pytest.mark.asyncio
    async def test_get_categories(self, mock_client, sample_categories_response):
        """Test get_categories method."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = sample_categories_response
        mock_client._http.request = AsyncMock(return_value=mock_response)
        
        categories = await mock_client.get_categories()
        
        assert len(categories) == 4
        assert categories[0].category == "ai"
        assert categories[0].count == 25
    
    @pytest.mark.asyncio
    async def test_get_vendor_health(self, mock_client, sample_health_checks):
        """Test get_vendor_health method."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = sample_health_checks
        mock_client._http.request = AsyncMock(return_value=mock_response)
        
        checks = await mock_client.get_vendor_health(123, limit=10)
        
        assert len(checks) == 2
        assert checks[0].is_healthy is True
        assert checks[1].is_healthy is False
        assert checks[1].error == "Service unavailable"
    
    @pytest.mark.asyncio
    async def test_quick_search(self, mock_client):
        """Test quick_search method."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "results": [
                {"id": 1, "serviceName": "Weather API", "slug": "weather", "category": "weather", "rating": 4.5},
                {"id": 2, "serviceName": "Weather Pro", "slug": "weather-pro", "category": "weather", "rating": 4.8},
            ]
        }
        mock_client._http.request = AsyncMock(return_value=mock_response)
        
        results = await mock_client.quick_search("weath", limit=5)
        
        assert len(results) == 2
        assert results[0].service_name == "Weather API"
    
    @pytest.mark.asyncio
    async def test_api_error_handling(self, mock_client):
        """Test error handling for API errors."""
        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.json.return_value = {"error": "Internal server error"}
        mock_client._http.request = AsyncMock(return_value=mock_response)
        
        with pytest.raises(DiscoveryError) as exc_info:
            await mock_client.search("test")
        
        assert "Internal server error" in str(exc_info.value)
    
    @pytest.mark.asyncio
    async def test_timeout_handling(self, mock_client):
        """Test handling of request timeouts."""
        mock_client._http.request = AsyncMock(
            side_effect=httpx.TimeoutException("Connection timed out")
        )
        
        with pytest.raises(DiscoveryError) as exc_info:
            await mock_client.search("test")
        
        assert "timeout" in str(exc_info.value).lower()
    
    @pytest.mark.asyncio
    async def test_network_error_handling(self, mock_client):
        """Test handling of network errors."""
        mock_client._http.request = AsyncMock(
            side_effect=httpx.RequestError("Connection refused")
        )
        
        with pytest.raises(DiscoveryError) as exc_info:
            await mock_client.search("test")
        
        assert "Network error" in str(exc_info.value)


# =============================================================================
# HealthCheck Tests
# =============================================================================

class TestHealthCheck:
    """Tests for HealthCheck dataclass."""
    
    def test_from_dict(self):
        """Test parsing health check from API response."""
        data = {
            "id": 1001,
            "vendorId": 123,
            "isHealthy": True,
            "responseTimeMs": 42,
            "statusCode": 200,
            "checkedAt": "2024-01-15T10:30:00Z",
        }
        
        check = HealthCheck.from_dict(data)
        
        assert check.id == 1001
        assert check.vendor_id == 123
        assert check.is_healthy is True
        assert check.response_time_ms == 42
        assert check.status_code == 200
        assert check.error is None
    
    def test_from_dict_with_error(self):
        """Test parsing failed health check."""
        data = {
            "id": 1002,
            "vendorId": 123,
            "isHealthy": False,
            "responseTimeMs": 5000,
            "statusCode": 503,
            "error": "Service unavailable",
        }
        
        check = HealthCheck.from_dict(data)
        
        assert check.is_healthy is False
        assert check.error == "Service unavailable"


# =============================================================================
# QuickSearchResult Tests
# =============================================================================

class TestQuickSearchResult:
    """Tests for QuickSearchResult dataclass."""
    
    def test_from_dict(self):
        """Test parsing quick search result."""
        data = {
            "id": 1,
            "serviceName": "Weather API",
            "slug": "weather-api",
            "category": "weather",
            "rating": 4.5,
        }
        
        result = QuickSearchResult.from_dict(data)
        
        assert result.id == 1
        assert result.service_name == "Weather API"
        assert result.slug == "weather-api"
        assert result.category == "weather"
        assert result.rating == 4.5


# =============================================================================
# CategoryInfo Tests
# =============================================================================

class TestCategoryInfo:
    """Tests for CategoryInfo dataclass."""
    
    def test_from_dict(self):
        """Test parsing category info."""
        data = {"category": "ai", "count": 25}
        
        info = CategoryInfo.from_dict(data)
        
        assert info.category == "ai"
        assert info.count == 25


# =============================================================================
# Integration Test (Import Test)
# =============================================================================

class TestImports:
    """Test that all exports are accessible."""
    
    def test_import_from_machpay(self):
        """Test importing discovery classes from main package."""
        from machpay import (
            DiscoveryClient,
            VendorInfo,
            VendorMetrics,
            VendorPricing,
            VendorEndpoint,
            SearchResult,
            CategoryInfo,
            QuickSearchResult,
            HealthCheck,
        )
        
        # Verify they're the correct types
        assert DiscoveryClient is not None
        assert VendorInfo is not None

