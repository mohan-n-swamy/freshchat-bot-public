"""NorthstarOps OMS API client.

Retrieves order details by order ID.
Same endpoints as freshchat-bot oms-client.ts, reimplemented in Python.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 10.0


class OMSClient:
    """Async client for NorthstarOps Order Management System API."""

    def __init__(self, base_url: str, api_key: str) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._client = httpx.AsyncClient(
            base_url=self._base_url,
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            timeout=DEFAULT_TIMEOUT,
        )

    async def get_order(self, order_id: str) -> dict[str, Any] | None:
        """Get full order details by order ID.

        Args:
            order_id: Order ID (e.g., BLR1234567).

        Returns:
            Order detail dict, or None if not found.
        """
        if not order_id:
            return None

        try:
            resp = await self._client.get(f"/orders/{order_id}")
            if resp.status_code == 404:
                logger.info("OMS: order not found: %s", order_id)
                return None
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPStatusError as e:
            logger.error(
                "OMS get_order failed: status=%d, order_id=%s",
                e.response.status_code,
                order_id,
            )
            return None
        except httpx.HTTPError:
            logger.exception(
                "OMS get_order network error: order_id=%s", order_id
            )
            return None

    async def get_order_status(self, order_id: str) -> str | None:
        """Get just the status of an order.

        Returns:
            Status string (e.g., 'confirmed', 'completed', 'cancelled'),
            or None on failure.
        """
        order = await self.get_order(order_id)
        if order:
            return order.get("status")
        return None

    async def close(self) -> None:
        """Close the HTTP client."""
        await self._client.aclose()
