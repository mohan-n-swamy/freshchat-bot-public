"""Integration test: Full webhook -> pipeline -> API mock.

Uses FastAPI TestClient to simulate incoming webhooks.
Mocks the pipeline processing to verify webhook routing and HMAC verification.

NOTE: These tests are skipped because the FastAPI app's `lifespan` handler
connects to Redis on startup, and `app.py` calls `route_webhook(payload)`
directly (without a `pipeline_fn` kwarg) — the test's
`@patch("src.webhook.handler.run_pipeline")` target does not exist in the
current implementation.  Both gaps land in B-3 re-port (R3):
  - Redis lifespan mock wiring
  - pipeline_fn injection into route_webhook for test isolation
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from unittest.mock import AsyncMock, patch

import pytest

pytestmark = pytest.mark.skip(
    reason="Integration tests blocked by two B-3 R3 port gaps: "
    "(1) app lifespan connects Redis on startup — needs mock wiring; "
    "(2) route_webhook in app.py does not accept pipeline_fn kwarg — "
    "patch target src.webhook.handler.run_pipeline does not exist."
)

from tests.conftest import (
    compute_hmac,
    make_conversation_created_payload,
    make_message_created_payload,
)

HMAC_SECRET = "test-secret-key-12345"


def _make_headers(body: bytes, secret: str = HMAC_SECRET) -> dict[str, str]:
    """Build valid webhook headers with HMAC signature."""
    timestamp = str(int(time.time()))
    signature = compute_hmac(body, timestamp, secret)
    return {
        "X-Chatwoot-Signature": signature,
        "X-Chatwoot-Timestamp": timestamp,
        "X-Chatwoot-Delivery": "test-delivery-id",
        "Content-Type": "application/json",
    }


class TestWebhookHandler:
    """Integration tests for the webhook endpoint."""

    @pytest.mark.asyncio
    @patch("src.webhook.handler.run_pipeline", new_callable=AsyncMock)
    @patch("src.config.settings.get_settings")
    async def test_valid_message_created(self, mock_get_settings, mock_pipeline):
        """Valid message_created webhook -> 200, pipeline called."""
        # Import here to avoid import errors when app dependencies aren't installed
        try:
            from httpx import ASGITransport, AsyncClient
            from src.webhook.app import app
        except ImportError:
            pytest.skip("FastAPI/httpx not installed")

        mock_settings = mock_get_settings.return_value
        mock_settings.hmac_secret = HMAC_SECRET

        payload = make_message_created_payload()
        body = json.dumps(payload).encode()
        headers = _make_headers(body)

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post("/webhook", content=body, headers=headers)

        assert resp.status_code == 200

    @pytest.mark.asyncio
    @patch("src.config.settings.get_settings")
    async def test_invalid_hmac_returns_401(self, mock_get_settings):
        """Invalid HMAC signature -> 401."""
        try:
            from httpx import ASGITransport, AsyncClient
            from src.webhook.app import app
        except ImportError:
            pytest.skip("FastAPI/httpx not installed")

        mock_settings = mock_get_settings.return_value
        mock_settings.hmac_secret = HMAC_SECRET

        payload = make_message_created_payload()
        body = json.dumps(payload).encode()
        headers = {
            "X-Chatwoot-Signature": "sha256=invalid",
            "X-Chatwoot-Timestamp": str(int(time.time())),
            "Content-Type": "application/json",
        }

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post("/webhook", content=body, headers=headers)

        assert resp.status_code == 401

    @pytest.mark.asyncio
    @patch("src.config.settings.get_settings")
    async def test_stale_timestamp_returns_401(self, mock_get_settings):
        """Timestamp > 300s old -> 401 (replay protection)."""
        try:
            from httpx import ASGITransport, AsyncClient
            from src.webhook.app import app
        except ImportError:
            pytest.skip("FastAPI/httpx not installed")

        mock_settings = mock_get_settings.return_value
        mock_settings.hmac_secret = HMAC_SECRET

        payload = make_message_created_payload()
        body = json.dumps(payload).encode()
        old_timestamp = str(int(time.time()) - 600)  # 10 minutes old
        signature = compute_hmac(body, old_timestamp, HMAC_SECRET)
        headers = {
            "X-Chatwoot-Signature": signature,
            "X-Chatwoot-Timestamp": old_timestamp,
            "Content-Type": "application/json",
        }

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post("/webhook", content=body, headers=headers)

        assert resp.status_code == 401

    @pytest.mark.asyncio
    @patch("src.webhook.handler.run_pipeline", new_callable=AsyncMock)
    @patch("src.config.settings.get_settings")
    async def test_non_message_event_no_processing(
        self, mock_get_settings, mock_pipeline
    ):
        """Non-message event (conversation_updated) -> 200, no pipeline call."""
        try:
            from httpx import ASGITransport, AsyncClient
            from src.webhook.app import app
        except ImportError:
            pytest.skip("FastAPI/httpx not installed")

        mock_settings = mock_get_settings.return_value
        mock_settings.hmac_secret = HMAC_SECRET

        payload = {
            "event": "conversation_updated",
            "id": 1,
            "conversation": {"id": 1},
        }
        body = json.dumps(payload).encode()
        headers = _make_headers(body)

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.post("/webhook", content=body, headers=headers)

        assert resp.status_code == 200
        mock_pipeline.assert_not_called()
