"""Provider-abstracted web search service with Tavily implementation."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod

import httpx

from app.config import Settings
from app.schemas.research import RawSearchResult
from app.utils.exceptions import ConfigurationError, ProviderError, RateLimitError
from app.utils.url_utils import normalize_url

logger = logging.getLogger(__name__)


class SearchProvider(ABC):
    """Abstract web search provider so alternatives can be plugged in easily."""

    name: str

    @abstractmethod
    async def search(self, query: str, max_results: int = 6) -> list[RawSearchResult]:
        """Execute a web search and return deduplicated normalized results."""


class TavilySearchProvider(SearchProvider):
    """Tavily Search API implementation."""

    name = "tavily"
    ENDPOINT = "https://api.tavily.com/search"

    def __init__(
        self,
        api_key: str,
        timeout_seconds: float = 25.0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_key.strip():
            raise ConfigurationError(
                "TAVILY_API_KEY is not configured. Set TAVILY_API_KEY in your .env file "
                "or environment variables to perform live web research."
            )
        self.api_key = api_key.strip()
        self.timeout_seconds = timeout_seconds
        self._http_client = http_client

    async def search(self, query: str, max_results: int = 6) -> list[RawSearchResult]:
        payload = {
            "api_key": self.api_key,
            "query": query.strip()[:380],
            "search_depth": "advanced",
            "max_results": max(1, min(max_results, 15)),
            "include_answer": False,
            "include_raw_content": False,
        }
        try:
            if self._http_client is not None:
                resp = await self._http_client.post(
                    self.ENDPOINT, json=payload, timeout=self.timeout_seconds
                )
            else:
                async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                    resp = await client.post(self.ENDPOINT, json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderError(f"Tavily search timed out for query '{query[:60]}': {exc}")
        except httpx.HTTPError as exc:
            raise ProviderError(f"Tavily search network error: {exc}")

        if resp.status_code == 429:
            raise RateLimitError("Tavily API rate limit reached.")
        if resp.status_code == 401:
            raise ConfigurationError("Tavily API authentication failed (401). Check TAVILY_API_KEY.")
        if resp.status_code >= 400:
            raise ProviderError(f"Tavily search error ({resp.status_code}): {resp.text[:300]}")

        data = resp.json()
        raw_results = data.get("results") or []
        results: list[RawSearchResult] = []
        seen_urls: set[str] = set()

        for item in raw_results:
            url = (item.get("url") or "").strip()
            norm = normalize_url(url)
            if not norm or norm in seen_urls:
                continue
            seen_urls.add(norm)
            results.append(
                RawSearchResult(
                    title=(item.get("title") or norm).strip()[:500],
                    url=url,
                    snippet=(item.get("content") or "").strip(),
                    published_date=item.get("published_date") or None,
                    score=float(item.get("score") or 0.0),
                    raw_content=item.get("raw_content") or None,
                )
            )
        return results


def get_search_provider(settings: Settings) -> SearchProvider:
    """Factory returning the configured search provider implementation."""
    provider_name = settings.search_provider.strip().lower()
    if provider_name == "tavily":
        return TavilySearchProvider(
            api_key=settings.tavily_api_key,
            timeout_seconds=settings.search_timeout_seconds,
        )
    raise ConfigurationError(
        f"Unsupported SEARCH_PROVIDER '{settings.search_provider}'. Supported: tavily."
    )
