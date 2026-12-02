"""NorthstarOps CRM API client.

Ported faithfully from freshchat-bot src/integrations/crm-client.ts.

Base URL: https://api.ops.example.org/api/v2/crm (config.crm.apiUrl)
Auth: Static api-key + service headers (no expiry)

Endpoints:
  GET /request-list/?mobile_number={phone}
  GET /request-detail/?mobile_number={phone}&request_id={id}
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from src.utils.phone import mask_phone

logger = logging.getLogger(__name__)

# Timeout matches TS: 15_000ms
DEFAULT_TIMEOUT = 15.0

# Human-readable error labels from the TS bot
_CRM_ERROR_LABELS: dict[int, str] = {
    400: "Bad request",
    401: "Authentication failed",
    403: "Authentication failed",
    404: "Endpoint not found",
    429: "Rate limited",
}


class CRMClient:
    """Async client for NorthstarOps CRM API.

    Auth uses static api-key + service headers (not Bearer token).
    This matches the TS bot exactly.
    """

    def __init__(
        self,
        base_url: str,
        api_key: str,
        service_name: str = "FRESHCHAT_CRM_AUTOMATION",
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._service_name = service_name
        self._client = httpx.AsyncClient(
            base_url=self._base_url,
            headers={
                "Content-Type": "application/json",
                "service": self._service_name,
                "api-key": self._api_key,
            },
            timeout=DEFAULT_TIMEOUT,
        )

    def _log_error(
        self,
        method: str,
        error: Exception,
        meta: dict[str, Any],
    ) -> None:
        """Log CRM API errors with human-readable labels."""
        if isinstance(error, httpx.HTTPStatusError):
            status = error.response.status_code
            label = _CRM_ERROR_LABELS.get(status)
            if label is None:
                label = (
                    "Server error"
                    if status and status >= 500
                    else f"HTTP {status} error"
                )
            logger.error(
                "[CRM] %s: %s (%d). %s",
                method,
                label,
                status,
                meta,
            )
        else:
            logger.exception("[CRM] %s: Unexpected error. %s", method, meta)

    async def get_request_list(
        self, phone: str
    ) -> dict[str, Any] | None:
        """GET /request-list/?mobile_number={phone}

        Returns the full CRM response dict, or None on error.
        """
        logger.info("[CRM] getRequestList phone=%s", mask_phone(phone))
        try:
            resp = await self._client.get(
                "/request-list/",
                params={"mobile_number": phone},
            )
            resp.raise_for_status()
            logger.info("[CRM] getRequestList success phone=%s", mask_phone(phone))
            return resp.json()
        except Exception as e:
            self._log_error("getRequestList", e, {"phone": mask_phone(phone)})
            return None

    async def get_request_detail(
        self, phone: str, request_id: str
    ) -> dict[str, Any] | None:
        """GET /request-detail/?mobile_number={phone}&request_id={id}

        Returns the full CRM response dict, or None on error.
        """
        logger.info(
            "[CRM] getRequestDetail phone=%s, requestId=%s",
            mask_phone(phone),
            request_id,
        )
        try:
            resp = await self._client.get(
                "/request-detail/",
                params={
                    "mobile_number": phone,
                    "request_id": request_id,
                },
            )
            resp.raise_for_status()
            logger.info(
                "[CRM] getRequestDetail success phone=%s, requestId=%s",
                mask_phone(phone),
                request_id,
            )
            return resp.json()
        except Exception as e:
            self._log_error(
                "getRequestDetail",
                e,
                {"phone": mask_phone(phone), "requestId": request_id},
            )
            return None

    async def close(self) -> None:
        """Close the HTTP client."""
        await self._client.aclose()
