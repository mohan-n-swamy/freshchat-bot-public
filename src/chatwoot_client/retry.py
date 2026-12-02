"""Exponential backoff retry logic for HTTP requests.

Retries on 429 (rate limit) and 5xx (server error).
Max 3 retries with exponential backoff: 1s, 2s, 4s.
"""

from __future__ import annotations

import asyncio
from typing import Any, Callable, Coroutine

import httpx

from src.utils.logger import get_logger

logger = get_logger(__name__)

MAX_RETRIES = 3
BASE_DELAY_SECONDS = 1.0


class MaxRetriesExceeded(Exception):
    """Raised when all retry attempts are exhausted."""

    def __init__(self, status_code: int, detail: str = ""):
        self.status_code = status_code
        self.detail = detail
        super().__init__(f"Max retries exceeded: HTTP {status_code} - {detail}")


async def with_retry(
    fn: Callable[..., Coroutine[Any, Any, httpx.Response]],
    *args: Any,
    **kwargs: Any,
) -> httpx.Response:
    """Execute an async HTTP call with exponential backoff retry.

    Retries on:
        - 429 (Too Many Requests)
        - 5xx (Server Errors)

    Does NOT retry on:
        - 401 (auth error -- config problem, stop immediately)
        - 404, 422 (client errors -- skip)
        - 2xx (success)

    Args:
        fn: Async callable that returns an httpx.Response.
        *args, **kwargs: Passed to fn.

    Returns:
        httpx.Response on success.

    Raises:
        MaxRetriesExceeded: After all retries exhausted.
        httpx.HTTPStatusError: On non-retryable client errors (401).
    """
    last_response: httpx.Response | None = None

    for attempt in range(MAX_RETRIES + 1):
        try:
            response = await fn(*args, **kwargs)

            if response.status_code < 400:
                return response

            # Non-retryable errors
            if response.status_code == 401:
                logger.critical(
                    "Chatwoot API 401 -- check bot token configuration"
                )
                response.raise_for_status()

            if response.status_code in (404, 422):
                logger.warning(
                    "Chatwoot API %d: %s", response.status_code, response.text[:200]
                )
                return response

            # Retryable errors: 429, 5xx
            last_response = response
            if attempt < MAX_RETRIES:
                delay = BASE_DELAY_SECONDS * (2**attempt)
                logger.warning(
                    "Chatwoot API %d, retrying in %.1fs (attempt %d/%d)",
                    response.status_code,
                    delay,
                    attempt + 1,
                    MAX_RETRIES,
                )
                await asyncio.sleep(delay)
            else:
                raise MaxRetriesExceeded(
                    response.status_code,
                    response.text[:200],
                )

        except httpx.RequestError as exc:
            last_response = None
            if attempt < MAX_RETRIES:
                delay = BASE_DELAY_SECONDS * (2**attempt)
                logger.warning(
                    "HTTP request error: %s, retrying in %.1fs (attempt %d/%d)",
                    str(exc),
                    delay,
                    attempt + 1,
                    MAX_RETRIES,
                )
                await asyncio.sleep(delay)
            else:
                raise MaxRetriesExceeded(0, str(exc)) from exc

    # Should not reach here, but safety net
    raise MaxRetriesExceeded(
        last_response.status_code if last_response else 0,
        "Exhausted retries",
    )
