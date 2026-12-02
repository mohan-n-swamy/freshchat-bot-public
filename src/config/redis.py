"""Redis connection pool (async)."""

from __future__ import annotations

import redis.asyncio as aioredis

_pool: aioredis.Redis | None = None


async def get_redis(url: str = "redis://localhost:6379/1") -> aioredis.Redis:
    """Return a shared async Redis connection.

    Creates the connection pool on first call. Subsequent calls reuse it.
    """
    global _pool
    if _pool is None:
        _pool = aioredis.from_url(
            url,
            decode_responses=True,
            max_connections=10,
        )
    return _pool


async def close_redis() -> None:
    """Close the Redis connection pool. Call on app shutdown."""
    global _pool
    if _pool is not None:
        await _pool.aclose()
        _pool = None
