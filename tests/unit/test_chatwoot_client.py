"""Tests for the Chatwoot async HTTP client and retry logic."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import httpx
import pytest
import respx

from src.chatwoot_client.client import ChatwootAPIError, ChatwootClient
from src.chatwoot_client.retry import MaxRetriesExceeded, with_retry


# --- ChatwootClient tests ---


class TestChatwootClient:
    """Tests for ChatwootClient methods."""

    @pytest.fixture
    def client(self) -> ChatwootClient:
        return ChatwootClient(
            base_url="https://chatwoot.test.com",
            token="test-token",
            account_id=1,
        )

    @respx.mock
    @pytest.mark.asyncio
    async def test_send_message_success(self, client: ChatwootClient) -> None:
        """Successful send_message returns parsed response."""
        route = respx.post(
            "https://chatwoot.test.com/api/v1/accounts/1/conversations/100/messages"
        ).mock(
            return_value=httpx.Response(
                200,
                json={"id": 999, "content": "Hello", "message_type": 1},
            )
        )

        result = await client.send_message(100, "Hello")
        assert result["id"] == 999
        assert result["content"] == "Hello"

    @respx.mock
    @pytest.mark.asyncio
    async def test_send_message_private_note(self, client: ChatwootClient) -> None:
        """Private note passes private=true in payload."""
        route = respx.post(
            "https://chatwoot.test.com/api/v1/accounts/1/conversations/100/messages"
        ).mock(return_value=httpx.Response(200, json={"id": 1}))

        await client.send_message(100, "Agent note", private=True)
        request = route.calls[0].request
        body = request.content.decode()
        assert '"private":true' in body or '"private": true' in body

    @respx.mock
    @pytest.mark.asyncio
    async def test_assign_conversation(self, client: ChatwootClient) -> None:
        """assign_conversation sends correct payload."""
        respx.post(
            "https://chatwoot.test.com/api/v1/accounts/1/conversations/100/assignments"
        ).mock(return_value=httpx.Response(200, json={"success": True}))

        result = await client.assign_conversation(100, team_id=2)
        assert result["success"] is True

    @respx.mock
    @pytest.mark.asyncio
    async def test_update_conversation(self, client: ChatwootClient) -> None:
        """update_conversation sends PATCH with kwargs."""
        respx.patch(
            "https://chatwoot.test.com/api/v1/accounts/1/conversations/100"
        ).mock(return_value=httpx.Response(200, json={"id": 100, "status": "open"}))

        result = await client.update_conversation(100, status="open")
        assert result["status"] == "open"

    @respx.mock
    @pytest.mark.asyncio
    async def test_resolve_conversation(self, client: ChatwootClient) -> None:
        """resolve_conversation sends status=resolved."""
        route = respx.patch(
            "https://chatwoot.test.com/api/v1/accounts/1/conversations/100"
        ).mock(
            return_value=httpx.Response(200, json={"id": 100, "status": "resolved"})
        )

        result = await client.resolve_conversation(100)
        assert result["status"] == "resolved"

    @respx.mock
    @pytest.mark.asyncio
    async def test_update_contact(self, client: ChatwootClient) -> None:
        """update_contact sends PATCH with custom_attributes."""
        respx.patch(
            "https://chatwoot.test.com/api/v1/accounts/1/contacts/500"
        ).mock(
            return_value=httpx.Response(
                200,
                json={"id": 500, "custom_attributes": {"city": "Mumbai"}},
            )
        )

        result = await client.update_contact(
            500, custom_attributes={"city": "Mumbai"}
        )
        assert result["custom_attributes"]["city"] == "Mumbai"

    @respx.mock
    @pytest.mark.asyncio
    async def test_get_messages(self, client: ChatwootClient) -> None:
        """get_messages returns list from payload key."""
        respx.get(
            "https://chatwoot.test.com/api/v1/accounts/1/conversations/100/messages"
        ).mock(
            return_value=httpx.Response(
                200,
                json={"payload": [{"id": 1, "content": "hi"}]},
            )
        )

        result = await client.get_messages(100)
        assert len(result) == 1
        assert result[0]["content"] == "hi"

    @respx.mock
    @pytest.mark.asyncio
    async def test_404_returns_error_dict(self, client: ChatwootClient) -> None:
        """404 response returns error dict, does not raise."""
        respx.post(
            "https://chatwoot.test.com/api/v1/accounts/1/conversations/999/messages"
        ).mock(return_value=httpx.Response(404, text="Not Found"))

        result = await client.send_message(999, "hello")
        assert result["error"] == "not_found"

    @respx.mock
    @pytest.mark.asyncio
    async def test_422_returns_error_dict(self, client: ChatwootClient) -> None:
        """422 response returns error dict with detail."""
        respx.post(
            "https://chatwoot.test.com/api/v1/accounts/1/conversations/100/messages"
        ).mock(return_value=httpx.Response(422, text="Invalid content"))

        result = await client.send_message(100, "")
        assert result["error"] == "unprocessable"


# --- Retry logic tests ---


class TestRetryLogic:
    """Tests for exponential backoff retry."""

    @pytest.mark.asyncio
    async def test_success_no_retry(self) -> None:
        """200 response returns immediately, no retry."""
        mock_fn = AsyncMock(return_value=httpx.Response(200, json={"ok": True}))

        result = await with_retry(mock_fn)
        assert result.status_code == 200
        assert mock_fn.call_count == 1

    @pytest.mark.asyncio
    async def test_429_retries_then_succeeds(self) -> None:
        """429 triggers retry, succeeds on second attempt."""
        mock_fn = AsyncMock(
            side_effect=[
                httpx.Response(429, text="Rate limited"),
                httpx.Response(200, json={"ok": True}),
            ]
        )

        with patch("src.chatwoot_client.retry.asyncio.sleep", new_callable=AsyncMock):
            result = await with_retry(mock_fn)

        assert result.status_code == 200
        assert mock_fn.call_count == 2

    @pytest.mark.asyncio
    async def test_5xx_retries_then_succeeds(self) -> None:
        """500 triggers retry, succeeds on third attempt."""
        mock_fn = AsyncMock(
            side_effect=[
                httpx.Response(500, text="Server Error"),
                httpx.Response(502, text="Bad Gateway"),
                httpx.Response(200, json={"ok": True}),
            ]
        )

        with patch("src.chatwoot_client.retry.asyncio.sleep", new_callable=AsyncMock):
            result = await with_retry(mock_fn)

        assert result.status_code == 200
        assert mock_fn.call_count == 3

    @pytest.mark.asyncio
    async def test_401_raises_immediately(self) -> None:
        """401 raises without retry (config error)."""
        # httpx.Response.raise_for_status() requires a request to be attached;
        # without it httpx raises RuntimeError. Build a minimal request so
        # raise_for_status() can produce the expected HTTPStatusError.
        req = httpx.Request("POST", "https://chatwoot.test.com/api/v1/test")
        response_401 = httpx.Response(401, text="Unauthorized", request=req)
        mock_fn = AsyncMock(return_value=response_401)

        with pytest.raises(httpx.HTTPStatusError):
            await with_retry(mock_fn)

        assert mock_fn.call_count == 1

    @pytest.mark.asyncio
    async def test_max_retries_exceeded(self) -> None:
        """After max retries, raises MaxRetriesExceeded."""
        mock_fn = AsyncMock(
            return_value=httpx.Response(500, text="Server Error")
        )

        with patch("src.chatwoot_client.retry.asyncio.sleep", new_callable=AsyncMock):
            with pytest.raises(MaxRetriesExceeded) as exc_info:
                await with_retry(mock_fn)

        assert exc_info.value.status_code == 500
        assert mock_fn.call_count == 4  # initial + 3 retries

    @pytest.mark.asyncio
    async def test_404_no_retry(self) -> None:
        """404 returns immediately, no retry."""
        mock_fn = AsyncMock(
            return_value=httpx.Response(404, text="Not Found")
        )

        result = await with_retry(mock_fn)
        assert result.status_code == 404
        assert mock_fn.call_count == 1

    @pytest.mark.asyncio
    async def test_422_no_retry(self) -> None:
        """422 returns immediately, no retry."""
        mock_fn = AsyncMock(
            return_value=httpx.Response(422, text="Unprocessable")
        )

        result = await with_retry(mock_fn)
        assert result.status_code == 422
        assert mock_fn.call_count == 1
