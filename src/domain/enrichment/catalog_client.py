"""NorthstarOps catalog API client -- test & package catalog search.

Ported faithfully from freshchat-bot src/integrations/catalog-client.ts.

API: https://catalog.ops.example.org/api/v3/search/aggregated
  Params: query (string), city_code (CatalogRegion)
  Auth: none

Cache strategy (from TS):
  - Redis key: catalog:{city}:catalog
  - TTL: 25 hours (90000 seconds)
  - Cache stores the full unfiltered response; filtering happens at read time
    so cache remains reusable for any query.

Warm queries: multiple common letters to ensure broad coverage.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import httpx

from src.config.constants import CATALOG_REGIONS
from src.config.redis import get_redis

logger = logging.getLogger(__name__)

# Matches TS: 15_000ms timeout
DEFAULT_TIMEOUT = 15.0

CATALOG_BASE_URL = "https://catalog.ops.example.org/api/v3/search/aggregated"
CACHE_TTL_SECONDS = 90_000  # 25 hours
CACHE_KEY_PREFIX = "catalog"

# Queries used for cache warm. Multiple common letters ensure broad coverage --
# any test/package whose name doesn't contain 'a' will be caught by one of the
# other queries. Results are merged and deduped by ID.
WARM_QUERIES = ["a", "e", "i", "o", "u", "b", "c", "d", "t", "s"]


class CatalogClient:
    """Async client for NorthstarOps catalog (test catalog) API.

    No auth required (public API).
    """

    def __init__(self, redis_url: str = "redis://localhost:6379/1") -> None:
        self._redis_url = redis_url
        self._client = httpx.AsyncClient(timeout=DEFAULT_TIMEOUT)

    def _cache_key(self, city_code: str) -> str:
        return f"{CACHE_KEY_PREFIX}:{city_code}:catalog"

    async def _fetch_from_api(
        self, query: str, city_code: str
    ) -> dict[str, Any] | None:
        """Perform a live API call to catalog.

        Returns the raw (unfiltered) response, or None on error.
        """
        logger.info("[catalog] fetchFromAPI query=%s city=%s", query, city_code)
        try:
            resp = await self._client.get(
                CATALOG_BASE_URL,
                params={"query": query, "city_code": city_code},
            )
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPStatusError as e:
            logger.error(
                "[catalog] fetchFromAPI: API error status=%d url=%s city=%s query=%s",
                e.response.status_code,
                e.request.url,
                city_code,
                query,
            )
            return None
        except Exception:
            logger.exception(
                "[catalog] fetchFromAPI: Unexpected error city=%s query=%s",
                city_code,
                query,
            )
            return None

    async def search(
        self, query: str, city_code: str
    ) -> dict[str, Any] | None:
        """Search the test catalog for a specific query.

        Args:
            query: Search term (test name, condition, etc.).
            city_code: City code (BLR, HYD, MUM, NOA, DEL).

        Returns:
            Search response dict, or None on failure.
        """
        return await self._fetch_from_api(query, city_code)

    async def refresh_cache(self, city_code: str) -> None:
        """Warm (or refresh) the cache for a city by fetching a broad catalog.

        Called by the nightly cron and on manual admin request.
        Ported from TS refreshCache().
        """
        logger.info("[catalog] refreshCache start city=%s", city_code)

        # Fetch multiple queries in parallel and merge results for broad coverage
        tasks = [self._fetch_from_api(q, city_code) for q in WARM_QUERIES]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        valid_results = [
            r for r in results
            if isinstance(r, dict) and r is not None
        ]

        if not valid_results:
            logger.error(
                "[catalog] refreshCache: all warm queries returned null, "
                "cache NOT updated (city=%s)",
                city_code,
            )
            return

        # Merge and deduplicate by name + cityCode
        test_map: dict[str, Any] = {}
        package_map: dict[str, Any] = {}

        for data in valid_results:
            for t in data.get("tests", []):
                key = f"{t.get('testName', '')}:{t.get('cityCode', '')}"
                test_map[key] = t
            for p in data.get("packages", []):
                key = f"{p.get('packageName', '')}:{p.get('cityCode', '')}"
                package_map[key] = p

        merged = {
            "logisticTat": valid_results[0].get("logisticTat"),
            "tests": list(test_map.values()),
            "packages": list(package_map.values()),
            "tests_count": len(test_map),
            "packages_count": len(package_map),
        }

        key = self._cache_key(city_code)
        try:
            redis = await get_redis(self._redis_url)
            await redis.set(key, json.dumps(merged), ex=CACHE_TTL_SECONDS)
            logger.info(
                "[catalog] refreshCache: cache updated key=%s tests=%d "
                "packages=%d queriesSucceeded=%d/%d ttl=%d",
                key,
                merged["tests_count"],
                merged["packages_count"],
                len(valid_results),
                len(WARM_QUERIES),
                CACHE_TTL_SECONDS,
            )
        except Exception:
            logger.exception(
                "[catalog] refreshCache: failed to write cache key=%s", key
            )

    async def get_cached_catalog(
        self, city_code: str
    ) -> dict[str, Any] | None:
        """Get the cached catalog for a city.

        Returns None if cache miss or error.
        """
        key = self._cache_key(city_code)
        try:
            redis = await get_redis(self._redis_url)
            cached = await redis.get(key)
            if cached:
                return json.loads(cached)
            return None
        except Exception:
            logger.exception(
                "[catalog] get_cached_catalog failed key=%s", key
            )
            return None

    async def close(self) -> None:
        """Close the HTTP client."""
        await self._client.aclose()
