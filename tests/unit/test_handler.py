"""Tests for webhook event routing handler."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from src.webhook.handler import _is_incoming_message, _should_bot_handle, route_webhook
from tests.conftest import make_conversation_created_payload, make_message_created_payload


class TestIsIncomingMessage:
    """Tests for incoming message detection."""

    def test_string_incoming(self) -> None:
        assert _is_incoming_message({"message_type": "incoming"}) is True

    def test_int_incoming(self) -> None:
        assert _is_incoming_message({"message_type": 0}) is True

    def test_outgoing(self) -> None:
        assert _is_incoming_message({"message_type": "outgoing"}) is False

    def test_int_outgoing(self) -> None:
        assert _is_incoming_message({"message_type": 1}) is False

    def test_missing(self) -> None:
        assert _is_incoming_message({}) is False


class TestShouldBotHandle:
    """Tests for NEVER_INTERRUPT_HUMAN and status guards."""

    def test_pending_no_assignee(self) -> None:
        """Pending conversation, no assignee -- bot handles."""
        payload = make_message_created_payload(status="pending", assignee=None)
        assert _should_bot_handle(payload) is True

    def test_open_status_drops(self) -> None:
        """Open status means human took over -- bot drops."""
        payload = make_message_created_payload(status="open")
        assert _should_bot_handle(payload) is False

    def test_assignee_is_bot_allows(self) -> None:
        """Assignee is the bot itself -- bot handles."""
        payload = make_message_created_payload(assignee={"id": 42})
        assert _should_bot_handle(payload, bot_id=42) is True

    def test_assignee_is_human_drops(self) -> None:
        """Assignee is a human agent -- bot drops."""
        payload = make_message_created_payload(assignee={"id": 99})
        assert _should_bot_handle(payload, bot_id=42) is False

    def test_assignee_present_no_bot_id(self) -> None:
        """Assignee exists but bot_id not configured -- drops (safety)."""
        payload = make_message_created_payload(assignee={"id": 99})
        assert _should_bot_handle(payload, bot_id=None) is False


class TestRouteWebhook:
    """Tests for route_webhook dispatching."""

    @pytest.mark.asyncio
    async def test_conversation_created_calls_greeting(self) -> None:
        """conversation_created routes to greeting_fn."""
        payload = make_conversation_created_payload()
        greeting_fn = AsyncMock()

        result = await route_webhook(payload, greeting_fn=greeting_fn)
        assert result["status"] == "greeting_sent"
        greeting_fn.assert_called_once_with(payload)

    @pytest.mark.asyncio
    async def test_message_created_incoming_calls_pipeline(self) -> None:
        """message_created incoming routes to pipeline_fn."""
        payload = make_message_created_payload()
        pipeline_fn = AsyncMock()

        result = await route_webhook(payload, pipeline_fn=pipeline_fn)
        assert result["status"] == "pipeline_started"
        pipeline_fn.assert_called_once_with(payload)

    @pytest.mark.asyncio
    async def test_message_created_outgoing_ignored(self) -> None:
        """Outgoing message is ignored."""
        payload = make_message_created_payload(message_type="outgoing")
        pipeline_fn = AsyncMock()

        result = await route_webhook(payload, pipeline_fn=pipeline_fn)
        assert result["status"] == "ignored_non_incoming"
        pipeline_fn.assert_not_called()

    @pytest.mark.asyncio
    async def test_private_message_ignored(self) -> None:
        """Private (agent) message is ignored."""
        payload = make_message_created_payload(private=True)
        pipeline_fn = AsyncMock()

        result = await route_webhook(payload, pipeline_fn=pipeline_fn)
        assert result["status"] == "ignored_private"
        pipeline_fn.assert_not_called()

    @pytest.mark.asyncio
    async def test_open_conversation_dropped(self) -> None:
        """Message in open conversation is dropped."""
        payload = make_message_created_payload(status="open")
        pipeline_fn = AsyncMock()

        result = await route_webhook(payload, pipeline_fn=pipeline_fn)
        assert result["status"] == "dropped_guard"
        pipeline_fn.assert_not_called()

    @pytest.mark.asyncio
    async def test_human_assignee_dropped(self) -> None:
        """Message when human agent is assigned is dropped."""
        payload = make_message_created_payload(assignee={"id": 99})
        pipeline_fn = AsyncMock()

        result = await route_webhook(payload, pipeline_fn=pipeline_fn, bot_id=42)
        assert result["status"] == "dropped_guard"
        pipeline_fn.assert_not_called()

    @pytest.mark.asyncio
    async def test_unknown_event_acknowledged(self) -> None:
        """Unknown event type is acknowledged without processing."""
        payload = {"event": "conversation_updated", "id": 1}

        result = await route_webhook(payload)
        assert result["status"] == "acknowledged"

    @pytest.mark.asyncio
    async def test_resolved_event_acknowledged(self) -> None:
        """conversation_resolved is acknowledged."""
        payload = {"event": "conversation_resolved", "id": 1}

        result = await route_webhook(payload)
        assert result["status"] == "acknowledged"
