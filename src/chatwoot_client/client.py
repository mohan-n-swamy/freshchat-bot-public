"""Typed async HTTP client for the Chatwoot Application API.

All methods use the api_access_token header for authentication.
Retry logic is handled by retry.py for 429/5xx responses.
"""

from __future__ import annotations

from typing import Any

import httpx

from src.chatwoot_client.retry import MaxRetriesExceeded, with_retry
from src.utils.logger import get_logger

logger = get_logger(__name__)


class ChatwootAPIError(Exception):
    """Raised on non-retryable Chatwoot API errors."""

    def __init__(self, status_code: int, detail: str = ""):
        self.status_code = status_code
        self.detail = detail
        super().__init__(f"Chatwoot API error: HTTP {status_code} - {detail}")


class ChatwootClient:
    """Async client for Chatwoot Application API.

    Args:
        base_url: Chatwoot instance URL (e.g. https://chatwoot.example.com).
        token: Bot's API access token.
        account_id: Chatwoot account ID.
    """

    def __init__(self, base_url: str, token: str, account_id: int) -> None:
        self.base_url = f"{base_url.rstrip('/')}/api/v1/accounts/{account_id}"
        self.token = token
        self._client = httpx.AsyncClient(
            headers={
                "api_access_token": token,
                "Content-Type": "application/json",
            },
            timeout=httpx.Timeout(30.0, connect=10.0),
        )

    async def close(self) -> None:
        """Close the underlying HTTP client."""
        await self._client.aclose()

    # --- Conversations ---

    async def send_message(
        self,
        conversation_id: int,
        content: str,
        private: bool = False,
    ) -> dict[str, Any]:
        """Send a message to a conversation.

        POST /conversations/{id}/messages
        """
        url = f"{self.base_url}/conversations/{conversation_id}/messages"
        payload = {
            "content": content,
            "message_type": "outgoing",
            "private": private,
        }

        response = await with_retry(self._client.post, url, json=payload)
        return self._handle_response(response, "send_message")

    async def assign_conversation(
        self,
        conversation_id: int,
        assignee_id: int | None = None,
        team_id: int | None = None,
    ) -> dict[str, Any]:
        """Assign a conversation to an agent or team.

        POST /conversations/{id}/assignments
        """
        url = f"{self.base_url}/conversations/{conversation_id}/assignments"
        payload: dict[str, Any] = {}
        if assignee_id is not None:
            payload["assignee_id"] = assignee_id
        if team_id is not None:
            payload["team_id"] = team_id

        response = await with_retry(self._client.post, url, json=payload)
        return self._handle_response(response, "assign_conversation")

    async def update_conversation(
        self,
        conversation_id: int,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Update conversation attributes.

        PATCH /conversations/{id}

        Kwargs: status, priority, custom_attributes, etc.
        """
        url = f"{self.base_url}/conversations/{conversation_id}"
        payload = {k: v for k, v in kwargs.items() if v is not None}

        response = await with_retry(self._client.patch, url, json=payload)
        return self._handle_response(response, "update_conversation")

    async def update_contact(
        self,
        contact_id: int,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Update contact attributes.

        PATCH /contacts/{id}
        """
        url = f"{self.base_url}/contacts/{contact_id}"
        payload = {k: v for k, v in kwargs.items() if v is not None}

        response = await with_retry(self._client.patch, url, json=payload)
        return self._handle_response(response, "update_contact")

    async def get_messages(
        self,
        conversation_id: int,
        before: int | None = None,
    ) -> list[dict[str, Any]]:
        """Get messages for a conversation.

        GET /conversations/{id}/messages
        """
        url = f"{self.base_url}/conversations/{conversation_id}/messages"
        params: dict[str, Any] = {}
        if before is not None:
            params["before"] = before

        response = await with_retry(self._client.get, url, params=params)
        result = self._handle_response(response, "get_messages")

        # API returns {"payload": [...messages...]}
        if isinstance(result, dict):
            return result.get("payload", [])
        return result if isinstance(result, list) else []

    async def resolve_conversation(
        self,
        conversation_id: int,
    ) -> dict[str, Any]:
        """Resolve a conversation.

        PATCH /conversations/{id} with status=resolved
        """
        return await self.update_conversation(conversation_id, status="resolved")

    # --- Internal ---

    def _handle_response(
        self,
        response: httpx.Response,
        operation: str,
    ) -> dict[str, Any]:
        """Process API response, log errors, return parsed JSON.

        Non-retryable errors (404, 422) return the error body as-is.
        The caller decides whether to treat it as fatal.
        """
        if response.status_code == 404:
            logger.warning(
                "%s: 404 Not Found -- stale webhook or deleted resource",
                operation,
            )
            return {"error": "not_found", "status_code": 404}

        if response.status_code == 422:
            logger.warning(
                "%s: 422 Unprocessable -- %s",
                operation,
                response.text[:200],
            )
            return {"error": "unprocessable", "status_code": 422, "detail": response.text[:200]}

        if response.status_code >= 400:
            # Should not reach here after retry logic, but safety net
            raise ChatwootAPIError(response.status_code, response.text[:200])

        try:
            return response.json()  # type: ignore[no-any-return]
        except Exception:
            return {"raw": response.text}
