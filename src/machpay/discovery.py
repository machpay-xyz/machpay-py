"""
MachPay Marketplace Discovery — Vendor discovery for AI agents.

This module provides programmatic access to the MachPay Marketplace,
enabling AI agents to search, compare, and select API vendors based
on real-time performance metrics.

Example:
    >>> from machpay import MachPayClient
    >>> 
    >>> async with MachPayClient.from_env() as client:
    ...     # Search for weather APIs with high uptime
    ...     results = await client.discovery.search(
    ...         query="weather forecast",
    ...         min_uptime=99.5
    ...     )
    ...     
    ...     # Get the best vendor
    ...     best = results.top_by_rating(1)[0]
    ...     print(f"{best.name}: {best.metrics.uptime_pct}% uptime")
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, List, Optional, Union

import httpx

from machpay.exceptions import DiscoveryError, MachPayError, VendorNotFoundError


# =============================================================================
# Constants
# =============================================================================

DEFAULT_API_URL = "https://api.machpay.xyz"
DEFAULT_GATEWAY_URL = "https://gateway.machpay.xyz"
SDK_USER_AGENT = "MachPay-Python-SDK/0.1.0"


# =============================================================================
# Helper Functions
# =============================================================================

def _camel_to_snake(name: str) -> str:
    """Convert camelCase to snake_case."""
    result = []
    for i, char in enumerate(name):
        if char.isupper() and i > 0:
            result.append('_')
        result.append(char.lower())
    return ''.join(result)


def _parse_datetime(value: Optional[str]) -> Optional[datetime]:
    """Parse ISO datetime string to datetime object."""
    if not value:
        return None
    try:
        # Handle both formats: with and without timezone
        if value.endswith('Z'):
            value = value[:-1] + '+00:00'
        return datetime.fromisoformat(value)
    except (ValueError, TypeError):
        return None


# =============================================================================
# Data Classes
# =============================================================================

@dataclass
class VendorMetrics:
    """
    Performance metrics for a vendor.
    
    Contains real-time statistics about vendor reliability,
    latency, and usage that help agents make informed decisions.
    
    Attributes:
        uptime_pct: Uptime percentage (0-100).
        avg_latency_ms: Average response time in milliseconds.
        p95_latency_ms: 95th percentile latency.
        p99_latency_ms: 99th percentile latency.
        rating_score: Average rating (0.0-5.0 stars).
        total_requests: Total lifetime request count.
        success_rate: Success rate percentage (0-100).
        unique_agents: Number of distinct agents that used this vendor.
        last_request_at: Timestamp of most recent request.
    """
    uptime_pct: float = 100.0
    avg_latency_ms: int = 0
    p95_latency_ms: int = 0
    p99_latency_ms: int = 0
    rating_score: float = 5.0
    total_requests: int = 0
    success_rate: float = 100.0
    unique_agents: int = 0
    last_request_at: Optional[datetime] = None
    
    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VendorMetrics":
        """Create VendorMetrics from API response dictionary."""
        return cls(
            uptime_pct=float(data.get("uptimePct", data.get("uptime_pct", 100.0))),
            avg_latency_ms=int(data.get("avgLatencyMs", data.get("avg_latency_ms", 0))),
            p95_latency_ms=int(data.get("p95LatencyMs", data.get("p95_latency_ms", 0))),
            p99_latency_ms=int(data.get("p99LatencyMs", data.get("p99_latency_ms", 0))),
            rating_score=float(data.get("ratingScore", data.get("rating_score", 5.0))),
            total_requests=int(data.get("totalRequests", data.get("total_requests", 0))),
            success_rate=float(data.get("successRate", data.get("success_rate", 100.0))),
            unique_agents=int(data.get("uniqueAgents", data.get("unique_agents", 0))),
            last_request_at=_parse_datetime(
                data.get("lastRequestAt", data.get("last_request_at"))
            ),
        )
    
    def to_dict(self) -> dict[str, Any]:
        """Serialize to dictionary."""
        return {
            "uptime_pct": self.uptime_pct,
            "avg_latency_ms": self.avg_latency_ms,
            "p95_latency_ms": self.p95_latency_ms,
            "p99_latency_ms": self.p99_latency_ms,
            "rating_score": self.rating_score,
            "total_requests": self.total_requests,
            "success_rate": self.success_rate,
            "unique_agents": self.unique_agents,
            "last_request_at": self.last_request_at.isoformat() if self.last_request_at else None,
        }


@dataclass
class VendorPricing:
    """
    Pricing information for a vendor.
    
    Attributes:
        model: Pricing model ("per_request", "per_token", etc.).
        price_usd: Price per unit in USD.
        currency: Payment currency (always "USDC").
        rate_limit: Optional requests per minute limit.
        timeout_ms: Request timeout in milliseconds.
    """
    model: str = "per_request"
    price_usd: float = 0.001
    currency: str = "USDC"
    rate_limit: Optional[int] = None
    timeout_ms: int = 30000
    
    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VendorPricing":
        """Create VendorPricing from API response dictionary."""
        return cls(
            model=data.get("model", data.get("pricing_model", "per_request")),
            price_usd=float(data.get("priceUsd", data.get("price_usd", 
                          data.get("defaultPriceUsd", data.get("default_price_usd", 0.001))))),
            currency=data.get("currency", "USDC"),
            rate_limit=data.get("rateLimit", data.get("rate_limit")),
            timeout_ms=int(data.get("timeoutMs", data.get("timeout_ms", 30000))),
        )
    
    def to_dict(self) -> dict[str, Any]:
        """Serialize to dictionary."""
        return {
            "model": self.model,
            "price_usd": self.price_usd,
            "currency": self.currency,
            "rate_limit": self.rate_limit,
            "timeout_ms": self.timeout_ms,
        }


@dataclass
class VendorEndpoint:
    """
    API endpoint exposed by a vendor.
    
    Attributes:
        path: Endpoint path (e.g., "/current").
        method: HTTP method (GET, POST, etc.).
        name: Human-readable endpoint name.
        description: Optional endpoint description.
        price_usd: Override price (None = use vendor default).
    """
    path: str
    method: str = "GET"
    name: str = ""
    description: Optional[str] = None
    price_usd: Optional[float] = None
    
    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VendorEndpoint":
        """Create VendorEndpoint from API response dictionary."""
        price = data.get("priceUsd", data.get("price_usd"))
        return cls(
            path=data.get("path", ""),
            method=data.get("method", "GET").upper(),
            name=data.get("name", data.get("path", "")),
            description=data.get("description"),
            price_usd=float(price) if price is not None else None,
        )
    
    def to_dict(self) -> dict[str, Any]:
        """Serialize to dictionary."""
        return {
            "path": self.path,
            "method": self.method,
            "name": self.name,
            "description": self.description,
            "price_usd": self.price_usd,
        }


@dataclass
class HealthCheck:
    """
    Health check result for a vendor.
    
    Attributes:
        id: Health check record ID.
        vendor_id: Vendor ID.
        is_healthy: Whether the check passed.
        response_time_ms: Response time in milliseconds.
        status_code: HTTP status code returned.
        error: Error message if check failed.
        checked_at: Timestamp of the check.
    """
    id: int
    vendor_id: int
    is_healthy: bool
    response_time_ms: int
    status_code: Optional[int] = None
    error: Optional[str] = None
    checked_at: Optional[datetime] = None
    
    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HealthCheck":
        """Create HealthCheck from API response dictionary."""
        return cls(
            id=int(data.get("id", 0)),
            vendor_id=int(data.get("vendorId", data.get("vendor_id", 0))),
            is_healthy=bool(data.get("isHealthy", data.get("is_healthy", True))),
            response_time_ms=int(data.get("responseTimeMs", data.get("response_time_ms", 0))),
            status_code=data.get("statusCode", data.get("status_code")),
            error=data.get("error"),
            checked_at=_parse_datetime(data.get("checkedAt", data.get("checked_at"))),
        )


@dataclass
class VendorInfo:
    """
    Complete vendor information including metrics.
    
    This is the primary data structure returned by discovery searches.
    Contains all information needed to evaluate and connect to a vendor.
    
    Attributes:
        id: Unique vendor identifier.
        app_id: MachPay application ID (e.g., "mp_app_xyz123").
        slug: URL-friendly identifier (e.g., "openweather-pro").
        name: Human-readable service name.
        description: Service description.
        category: Service category (e.g., "weather", "ai", "data").
        logo_url: Optional URL to vendor logo.
        website_url: Optional vendor website URL.
        is_verified: Whether vendor is verified by MachPay.
        tags: List of tags for filtering.
        pricing: Pricing information.
        metrics: Performance metrics.
        endpoints: List of available endpoints.
        base_url: Base URL for direct API reference.
    
    Example:
        >>> vendor = results.vendors[0]
        >>> print(f"Name: {vendor.name}")
        >>> print(f"Gateway: {vendor.gateway_url()}")
        >>> print(f"Uptime: {vendor.metrics.uptime_pct}%")
    """
    id: int
    app_id: str
    slug: str
    name: str
    description: str
    category: str
    logo_url: Optional[str] = None
    website_url: Optional[str] = None
    is_verified: bool = False
    tags: List[str] = field(default_factory=list)
    pricing: VendorPricing = field(default_factory=VendorPricing)
    metrics: VendorMetrics = field(default_factory=VendorMetrics)
    endpoints: List[VendorEndpoint] = field(default_factory=list)
    base_url: str = ""
    
    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VendorInfo":
        """
        Create VendorInfo from API response dictionary.
        
        Handles both camelCase (API) and snake_case (internal) field names.
        """
        # Parse nested objects
        pricing_data = data.get("pricing", {})
        if not pricing_data:
            # Fallback: construct from flat fields
            pricing_data = {
                "priceUsd": data.get("defaultPriceUsd", data.get("default_price_usd", 0.001)),
            }
        
        metrics_data = data.get("metrics", {})
        if not metrics_data:
            # Fallback: construct from flat fields
            metrics_data = {
                "uptimePct": data.get("uptimePct", data.get("uptime_pct", 100.0)),
                "avgLatencyMs": data.get("avgLatencyMs", data.get("avg_latency_ms", 0)),
                "ratingScore": data.get("ratingScore", data.get("rating_score", 5.0)),
                "successRate": data.get("successRate", data.get("success_rate", 100.0)),
                "uniqueAgents": data.get("uniqueAgents", data.get("unique_agents", 0)),
            }
        
        endpoints_data = data.get("endpoints", [])
        endpoints = [VendorEndpoint.from_dict(e) for e in endpoints_data]
        
        tags = data.get("tags", [])
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]
        
        return cls(
            id=int(data.get("id", 0)),
            app_id=data.get("appId", data.get("app_id", f"mp_app_{data.get('id', 0)}")),
            slug=data.get("slug", ""),
            name=data.get("serviceName", data.get("service_name", data.get("name", "Unknown"))),
            description=data.get("description", ""),
            category=data.get("category", "other"),
            logo_url=data.get("logoUrl", data.get("logo_url")),
            website_url=data.get("websiteUrl", data.get("website_url")),
            is_verified=bool(data.get("isVerified", data.get("is_verified", False))),
            tags=tags,
            pricing=VendorPricing.from_dict(pricing_data),
            metrics=VendorMetrics.from_dict(metrics_data),
            endpoints=endpoints,
            base_url=data.get("baseUrl", data.get("base_url", "")),
        )
    
    def gateway_url(self) -> str:
        """
        Get the MachPay gateway URL for this vendor.
        
        Returns:
            str: Full gateway URL (e.g., "https://gateway.machpay.xyz/v/mp_app_xyz").
        """
        return f"{DEFAULT_GATEWAY_URL}/v/{self.app_id}"
    
    def best_price(self) -> float:
        """
        Get the lowest price among all endpoints.
        
        Returns:
            float: Lowest endpoint price, or default vendor price.
        """
        endpoint_prices = [e.price_usd for e in self.endpoints if e.price_usd is not None]
        if endpoint_prices:
            return min(endpoint_prices)
        return self.pricing.price_usd
    
    def to_dict(self) -> dict[str, Any]:
        """Serialize to dictionary."""
        return {
            "id": self.id,
            "app_id": self.app_id,
            "slug": self.slug,
            "name": self.name,
            "description": self.description,
            "category": self.category,
            "logo_url": self.logo_url,
            "website_url": self.website_url,
            "is_verified": self.is_verified,
            "tags": self.tags,
            "pricing": self.pricing.to_dict(),
            "metrics": self.metrics.to_dict(),
            "endpoints": [e.to_dict() for e in self.endpoints],
            "base_url": self.base_url,
            "gateway_url": self.gateway_url(),
        }


@dataclass
class CategoryInfo:
    """
    Category information with vendor count.
    
    Attributes:
        category: Category name (e.g., "ai", "weather").
        count: Number of vendors in this category.
    """
    category: str
    count: int
    
    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CategoryInfo":
        """Create CategoryInfo from API response dictionary."""
        return cls(
            category=data.get("category", ""),
            count=int(data.get("count", 0)),
        )


@dataclass
class QuickSearchResult:
    """
    Lightweight search result for autocomplete.
    
    Attributes:
        id: Vendor ID.
        service_name: Service name.
        slug: URL-friendly slug.
        category: Service category.
        rating: Rating score.
    """
    id: int
    service_name: str
    slug: str
    category: str
    rating: float
    
    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "QuickSearchResult":
        """Create QuickSearchResult from API response dictionary."""
        return cls(
            id=int(data.get("id", 0)),
            service_name=data.get("serviceName", data.get("service_name", "")),
            slug=data.get("slug", ""),
            category=data.get("category", ""),
            rating=float(data.get("rating", data.get("ratingScore", data.get("rating_score", 5.0)))),
        )


@dataclass
class SearchResult:
    """
    Vendor search result with pagination.
    
    Contains matching vendors plus pagination information
    and helper methods for common selection patterns.
    
    Attributes:
        vendors: List of matching vendors.
        total: Total number of matches (may exceed returned vendors).
        limit: Number of vendors requested per page.
        offset: Current pagination offset.
        has_more: Whether more results are available.
        categories: Faceted category counts for filtering.
    
    Example:
        >>> results = await client.discovery.search("weather")
        >>> print(f"Found {results.total} vendors")
        >>> 
        >>> # Get top 3 by rating
        >>> best = results.top_by_rating(3)
        >>> for v in best:
        ...     print(f"{v.name}: {v.metrics.rating_score}/5")
    """
    vendors: List[VendorInfo] = field(default_factory=list)
    total: int = 0
    limit: int = 20
    offset: int = 0
    has_more: bool = False
    categories: List[CategoryInfo] = field(default_factory=list)
    
    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SearchResult":
        """Create SearchResult from API response dictionary."""
        vendors_data = data.get("vendors", [])
        vendors = [VendorInfo.from_dict(v) for v in vendors_data]
        
        categories_data = data.get("categories", [])
        categories = [CategoryInfo.from_dict(c) for c in categories_data]
        
        return cls(
            vendors=vendors,
            total=int(data.get("total", len(vendors))),
            limit=int(data.get("limit", 20)),
            offset=int(data.get("offset", 0)),
            has_more=bool(data.get("hasMore", data.get("has_more", False))),
            categories=categories,
        )
    
    def top_by_rating(self, n: int = 5) -> List[VendorInfo]:
        """
        Get top N vendors sorted by rating score.
        
        Args:
            n: Number of vendors to return.
        
        Returns:
            List of top-rated vendors.
        """
        sorted_vendors = sorted(
            self.vendors,
            key=lambda v: v.metrics.rating_score,
            reverse=True
        )
        return sorted_vendors[:n]
    
    def top_by_uptime(self, n: int = 5) -> List[VendorInfo]:
        """
        Get top N vendors sorted by uptime percentage.
        
        Args:
            n: Number of vendors to return.
        
        Returns:
            List of vendors with highest uptime.
        """
        sorted_vendors = sorted(
            self.vendors,
            key=lambda v: v.metrics.uptime_pct,
            reverse=True
        )
        return sorted_vendors[:n]
    
    def cheapest(self, n: int = 5) -> List[VendorInfo]:
        """
        Get top N vendors sorted by lowest price.
        
        Args:
            n: Number of vendors to return.
        
        Returns:
            List of cheapest vendors.
        """
        sorted_vendors = sorted(
            self.vendors,
            key=lambda v: v.best_price()
        )
        return sorted_vendors[:n]
    
    def fastest(self, n: int = 5) -> List[VendorInfo]:
        """
        Get top N vendors sorted by lowest latency.
        
        Args:
            n: Number of vendors to return.
        
        Returns:
            List of fastest vendors.
        """
        sorted_vendors = sorted(
            self.vendors,
            key=lambda v: v.metrics.avg_latency_ms
        )
        return sorted_vendors[:n]
    
    def __len__(self) -> int:
        """Return number of vendors in this result page."""
        return len(self.vendors)
    
    def __iter__(self):
        """Iterate over vendors."""
        return iter(self.vendors)


# =============================================================================
# Discovery Client
# =============================================================================

class DiscoveryClient:
    """
    Client for MachPay Marketplace vendor discovery.
    
    Enables AI agents to search, compare, and select API vendors
    based on real-time performance metrics. This client provides
    programmatic access to the MachPay Marketplace.
    
    The DiscoveryClient is typically accessed via the main MachPayClient:
    
        >>> from machpay import MachPayClient
        >>> 
        >>> async with MachPayClient.from_env() as client:
        ...     # Search for weather APIs
        ...     results = await client.discovery.search(
        ...         query="weather",
        ...         min_uptime=99.0
        ...     )
        ...     
        ...     # Get the top-rated vendor
        ...     best = results.top_by_rating(1)[0]
        ...     print(f"{best.name}: {best.metrics.uptime_pct}% uptime")
        ...     
        ...     # Make a call through the vendor
        ...     await client.pay_and_call(
        ...         url=f"{best.gateway_url()}/current",
        ...         json={"city": "NYC"}
        ...     )
    
    Attributes:
        base_url: MachPay API base URL.
        timeout: Request timeout in seconds.
    """
    
    def __init__(
        self,
        base_url: str = DEFAULT_API_URL,
        api_key: Optional[str] = None,
        timeout: float = 30.0,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        """
        Initialize DiscoveryClient.
        
        Args:
            base_url: MachPay API base URL.
            api_key: Optional API key (not required for public discovery).
            timeout: Request timeout in seconds.
            http_client: Optional shared httpx client.
        """
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._timeout = timeout
        self._http = http_client
        self._owns_client = http_client is None
    
    async def _ensure_client(self) -> httpx.AsyncClient:
        """Get or create the HTTP client."""
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=self._timeout)
        return self._http
    
    async def close(self) -> None:
        """Close the HTTP client if we own it."""
        if self._owns_client and self._http is not None:
            await self._http.aclose()
            self._http = None
    
    def _build_url(self, path: str) -> str:
        """Build full API URL from path."""
        return f"{self.base_url}{path}"
    
    def _get_headers(self) -> dict[str, str]:
        """Get request headers."""
        headers = {
            "User-Agent": SDK_USER_AGENT,
            "Accept": "application/json",
        }
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers
    
    async def _request(
        self,
        method: str,
        path: str,
        params: Optional[dict[str, Any]] = None,
        json: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """
        Make HTTP request with error handling.
        
        Args:
            method: HTTP method (GET, POST, etc.).
            path: API path.
            params: Query parameters.
            json: JSON body.
        
        Returns:
            Parsed JSON response.
        
        Raises:
            DiscoveryError: On API error.
            VendorNotFoundError: On 404 response.
        """
        client = await self._ensure_client()
        url = self._build_url(path)
        headers = self._get_headers()
        
        # Filter out None params
        if params:
            params = {k: v for k, v in params.items() if v is not None}
        
        try:
            response = await client.request(
                method=method,
                url=url,
                headers=headers,
                params=params,
                json=json,
            )
            
            if response.status_code == 404:
                raise VendorNotFoundError(
                    f"Resource not found: {path}",
                    details={"path": path, "status_code": 404}
                )
            
            if response.status_code >= 400:
                error_msg = f"API error: {response.status_code}"
                try:
                    error_data = response.json()
                    error_msg = error_data.get("error", error_data.get("message", error_msg))
                except Exception:
                    pass
                raise DiscoveryError(
                    error_msg,
                    details={"status_code": response.status_code, "path": path}
                )
            
            return response.json()
        
        except httpx.TimeoutException as e:
            raise DiscoveryError(
                f"Request timeout after {self._timeout}s",
                details={"path": path, "timeout": self._timeout}
            ) from e
        
        except httpx.RequestError as e:
            raise DiscoveryError(
                f"Network error: {str(e)}",
                details={"path": path}
            ) from e
    
    # =========================================================================
    # Public Methods
    # =========================================================================
    
    async def search(
        self,
        query: str = "",
        categories: Optional[List[str]] = None,
        tags: Optional[List[str]] = None,
        min_uptime: Optional[float] = None,
        max_latency: Optional[int] = None,
        min_rating: Optional[float] = None,
        verified_only: bool = False,
        sort_by: str = "rating",
        limit: int = 20,
        offset: int = 0,
    ) -> SearchResult:
        """
        Search for vendors with filters.
        
        Searches the MachPay Marketplace for vendors matching the
        specified criteria. Results can be filtered by category,
        performance metrics, and sorted by various attributes.
        
        Args:
            query: Natural language search query (searches name, description).
            categories: Filter by categories (e.g., ["ai", "weather"]).
            tags: Filter by tags (e.g., ["enterprise", "fast"]).
            min_uptime: Minimum uptime percentage (0-100).
            max_latency: Maximum average latency in milliseconds.
            min_rating: Minimum rating (0-5).
            verified_only: Only return verified vendors.
            sort_by: Sort option: "rating", "uptime", "popular", "fastest", "recent".
            limit: Results per page (max 100).
            offset: Pagination offset.
        
        Returns:
            SearchResult with matching vendors and pagination info.
        
        Raises:
            DiscoveryError: On API error.
        
        Example:
            >>> results = await discovery.search(
            ...     query="weather API",
            ...     categories=["weather"],
            ...     min_uptime=99.5,
            ...     sort_by="rating"
            ... )
            >>> print(f"Found {results.total} vendors")
            >>> for v in results.vendors[:5]:
            ...     print(f"  {v.name}: {v.metrics.uptime_pct}% uptime")
        """
        params: dict[str, Any] = {
            "q": query if query else None,
            "sort": sort_by,
            "limit": min(limit, 100),
            "offset": offset,
        }
        
        if categories:
            params["categories"] = ",".join(categories)
        if tags:
            params["tags"] = ",".join(tags)
        if min_uptime is not None:
            params["min_uptime"] = min_uptime
        if max_latency is not None:
            params["max_latency"] = max_latency
        if min_rating is not None:
            params["min_rating"] = min_rating
        if verified_only:
            params["verified"] = "true"
        
        data = await self._request("GET", "/v1/marketplace/search", params=params)
        return SearchResult.from_dict(data)
    
    async def get_featured(self, limit: int = 10) -> List[VendorInfo]:
        """
        Get curated featured vendors.
        
        Returns a list of hand-picked featured vendors that are
        highlighted in the marketplace.
        
        Args:
            limit: Maximum number of vendors to return.
        
        Returns:
            List of featured VendorInfo objects.
        
        Example:
            >>> featured = await discovery.get_featured(5)
            >>> for v in featured:
            ...     print(f"⭐ {v.name}")
        """
        data = await self._request(
            "GET",
            "/v1/marketplace/featured",
            params={"limit": limit}
        )
        vendors_data = data.get("vendors", data if isinstance(data, list) else [])
        return [VendorInfo.from_dict(v) for v in vendors_data]
    
    async def get_vendor(self, vendor_id: Union[int, str]) -> VendorInfo:
        """
        Get vendor by ID or slug.
        
        Retrieves detailed information about a specific vendor.
        
        Args:
            vendor_id: Numeric vendor ID or string slug.
        
        Returns:
            VendorInfo with complete vendor details.
        
        Raises:
            VendorNotFoundError: If vendor doesn't exist.
        
        Example:
            >>> vendor = await discovery.get_vendor("openweather-pro")
            >>> print(f"Name: {vendor.name}")
            >>> print(f"Price: ${vendor.pricing.price_usd}/request")
        """
        data = await self._request("GET", f"/v1/marketplace/vendors/{vendor_id}")
        return VendorInfo.from_dict(data)
    
    async def get_vendor_health(
        self,
        vendor_id: int,
        limit: int = 24,
    ) -> List[HealthCheck]:
        """
        Get recent health check history for a vendor.
        
        Returns the most recent health check results, useful for
        evaluating a vendor's reliability over time.
        
        Args:
            vendor_id: Numeric vendor ID.
            limit: Maximum number of health checks to return.
        
        Returns:
            List of HealthCheck results, most recent first.
        
        Example:
            >>> health = await discovery.get_vendor_health(123, limit=10)
            >>> healthy_count = sum(1 for h in health if h.is_healthy)
            >>> print(f"Last 10 checks: {healthy_count}/10 healthy")
        """
        data = await self._request(
            "GET",
            f"/v1/marketplace/vendors/{vendor_id}/health",
            params={"limit": limit}
        )
        checks_data = data.get("checks", data if isinstance(data, list) else [])
        return [HealthCheck.from_dict(c) for c in checks_data]
    
    async def get_categories(self) -> List[CategoryInfo]:
        """
        Get all categories with vendor counts.
        
        Returns a list of all available categories along with
        the number of vendors in each category.
        
        Returns:
            List of CategoryInfo objects.
        
        Example:
            >>> categories = await discovery.get_categories()
            >>> for cat in categories:
            ...     print(f"{cat.category}: {cat.count} vendors")
        """
        data = await self._request("GET", "/v1/marketplace/categories")
        categories_data = data.get("categories", data if isinstance(data, list) else [])
        return [CategoryInfo.from_dict(c) for c in categories_data]
    
    async def get_vendors_by_category(
        self,
        category: str,
        limit: int = 20,
        offset: int = 0,
    ) -> SearchResult:
        """
        Get vendors in a specific category.
        
        Args:
            category: Category name (e.g., "ai", "weather", "data").
            limit: Results per page.
            offset: Pagination offset.
        
        Returns:
            SearchResult with vendors in the category.
        
        Example:
            >>> ai_vendors = await discovery.get_vendors_by_category("ai")
            >>> print(f"Found {ai_vendors.total} AI vendors")
        """
        data = await self._request(
            "GET",
            f"/v1/marketplace/categories/{category}",
            params={"limit": limit, "offset": offset}
        )
        return SearchResult.from_dict(data)
    
    async def quick_search(
        self,
        query: str,
        limit: int = 5,
    ) -> List[QuickSearchResult]:
        """
        Fast search for autocomplete suggestions.
        
        Performs a lightweight search optimized for autocomplete
        use cases. Returns minimal vendor information.
        
        Args:
            query: Search query string.
            limit: Maximum suggestions to return.
        
        Returns:
            List of QuickSearchResult objects.
        
        Example:
            >>> suggestions = await discovery.quick_search("weath")
            >>> for s in suggestions:
            ...     print(f"{s.service_name} ({s.category})")
        """
        data = await self._request(
            "GET",
            "/v1/marketplace/quick-search",
            params={"q": query, "limit": limit}
        )
        results_data = data.get("results", data if isinstance(data, list) else [])
        return [QuickSearchResult.from_dict(r) for r in results_data]
    
    # =========================================================================
    # Convenience Methods
    # =========================================================================
    
    async def find_best_vendor(
        self,
        query: str,
        min_uptime: float = 99.0,
        min_rating: float = 4.0,
    ) -> Optional[VendorInfo]:
        """
        Find the best vendor matching criteria.
        
        Convenience method that searches and returns the top-rated
        vendor meeting the specified requirements.
        
        Args:
            query: Search query.
            min_uptime: Minimum uptime percentage.
            min_rating: Minimum rating score.
        
        Returns:
            Best matching VendorInfo, or None if no match.
        
        Example:
            >>> best = await discovery.find_best_vendor(
            ...     "LLM API",
            ...     min_uptime=99.9,
            ...     min_rating=4.5
            ... )
            >>> if best:
            ...     print(f"Best: {best.name}")
        """
        results = await self.search(
            query=query,
            min_uptime=min_uptime,
            min_rating=min_rating,
            sort_by="rating",
            limit=1,
        )
        return results.vendors[0] if results.vendors else None
    
    async def find_cheapest_vendor(
        self,
        query: str,
        min_uptime: float = 95.0,
    ) -> Optional[VendorInfo]:
        """
        Find the cheapest vendor matching criteria.
        
        Convenience method that searches and returns the lowest-priced
        vendor meeting the uptime requirement.
        
        Args:
            query: Search query.
            min_uptime: Minimum uptime percentage.
        
        Returns:
            Cheapest matching VendorInfo, or None if no match.
        """
        results = await self.search(
            query=query,
            min_uptime=min_uptime,
            sort_by="rating",
            limit=20,
        )
        if not results.vendors:
            return None
        return results.cheapest(1)[0]
    
    async def find_fastest_vendor(
        self,
        query: str,
        min_uptime: float = 95.0,
    ) -> Optional[VendorInfo]:
        """
        Find the fastest vendor matching criteria.
        
        Convenience method that searches and returns the vendor
        with lowest average latency meeting the uptime requirement.
        
        Args:
            query: Search query.
            min_uptime: Minimum uptime percentage.
        
        Returns:
            Fastest matching VendorInfo, or None if no match.
        """
        results = await self.search(
            query=query,
            min_uptime=min_uptime,
            sort_by="fastest",
            limit=1,
        )
        return results.vendors[0] if results.vendors else None

