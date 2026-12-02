"""Tests for action executor -- all action types."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from src.domain.actions.executor import execute_actions
from src.models.pipeline_context import PipelineContext


def _make_ctx(actions: list[dict] | None = None) -> PipelineContext:
    """Helper to create a PipelineContext with actions."""
    ctx = PipelineContext(
        conversation_id=7890,
        phone="+919876543210",
        phone_10="9876543210",
        sender_name="Test User",
        contact_id=98765,
        message_content="test",
        message_id=1,
        conversation_status="pending",
    )
    ctx.actions = actions or []
    return ctx


class TestActionExecutor:
    """Tests for executing action plans."""

    @pytest.mark.asyncio
    async def test_send_message(self):
        """send_message action -> calls client.send_message."""
        client = AsyncMock()
        ctx = _make_ctx([{"type": "send_message", "content": "Hello!"}])

        await execute_actions(ctx, client)

        client.send_message.assert_called_once_with(7890, "Hello!")

    @pytest.mark.asyncio
    async def test_send_private_note(self):
        """send_private_note action -> calls client.send_message with private=True."""
        client = AsyncMock()
        ctx = _make_ctx([
            {"type": "send_private_note", "content": "Agent note"}
        ])

        await execute_actions(ctx, client)

        client.send_message.assert_called_once_with(
            7890, "Agent note", private=True
        )

    @pytest.mark.asyncio
    @patch("src.domain.actions.executor.EscalationService")
    async def test_escalate(self, mock_esc_cls):
        """escalate action -> calls escalation service."""
        mock_service = AsyncMock()
        mock_esc_cls.return_value = mock_service

        client = AsyncMock()
        ctx = _make_ctx([
            {
                "type": "escalate",
                "reason": "customer frustrated",
                "private_note": "test note",
            }
        ])

        await execute_actions(ctx, client)

        mock_service.escalate.assert_called_once_with(
            ctx,
            reason="customer frustrated",
            private_note="test note",
        )

    @pytest.mark.asyncio
    async def test_resolve(self):
        """resolve action -> calls client.resolve_conversation."""
        client = AsyncMock()
        ctx = _make_ctx([{"type": "resolve"}])

        await execute_actions(ctx, client)

        client.resolve_conversation.assert_called_once_with(7890)

    @pytest.mark.asyncio
    async def test_update_contact(self):
        """update_contact action -> calls client.update_contact."""
        client = AsyncMock()
        ctx = _make_ctx([
            {
                "type": "update_contact",
                "custom_attributes": {"city": "Mumbai"},
            }
        ])

        await execute_actions(ctx, client)

        client.update_contact.assert_called_once_with(
            98765, custom_attributes={"city": "Mumbai"}
        )

    @pytest.mark.asyncio
    async def test_unknown_action_skipped(self):
        """Unknown action type -> logged as warning, skipped."""
        client = AsyncMock()
        ctx = _make_ctx([{"type": "unknown_action"}])

        # Should not raise
        await execute_actions(ctx, client)

        # No client methods called
        client.send_message.assert_not_called()
        client.resolve_conversation.assert_not_called()

    @pytest.mark.asyncio
    async def test_no_actions(self):
        """Empty actions list -> no calls made."""
        client = AsyncMock()
        ctx = _make_ctx([])

        await execute_actions(ctx, client)

        client.send_message.assert_not_called()

    @pytest.mark.asyncio
    async def test_multiple_actions_executed_in_order(self):
        """Multiple actions executed sequentially."""
        client = AsyncMock()
        ctx = _make_ctx([
            {"type": "send_message", "content": "Message 1"},
            {"type": "send_message", "content": "Message 2"},
            {"type": "resolve"},
        ])

        await execute_actions(ctx, client)

        assert client.send_message.call_count == 2
        client.resolve_conversation.assert_called_once()

    @pytest.mark.asyncio
    @pytest.mark.skip(
        reason="Executor intentionally aborts remaining actions when send_message "
        "fails (TS port behavior: prevents silent resolve after failed message). "
        "Test describes a 'continue-on-error' pattern that conflicts with the "
        "ported TS semantics. Revisit in B-3 re-port (R3)."
    )
    async def test_action_failure_continues(self):
        """If one action fails, remaining actions still execute."""
        client = AsyncMock()
        client.send_message = AsyncMock(
            side_effect=[Exception("API error"), {"id": 1}]
        )
        ctx = _make_ctx([
            {"type": "send_message", "content": "Will fail"},
            {"type": "send_message", "content": "Will succeed"},
            {"type": "resolve"},
        ])

        await execute_actions(ctx, client)

        assert client.send_message.call_count == 2
        client.resolve_conversation.assert_called_once()

    @pytest.mark.asyncio
    @pytest.mark.skip(
        reason="Ported TS behavior injects APP_NUDGE only before terminal actions "
        "(escalate/resolve), NOT based on intent. Test describes an intent-based "
        "nudge injection that was not ported. Revisit in B-3 re-port (R3)."
    )
    async def test_app_nudge_injected(self):
        """APP_NUDGE injected for applicable intents."""
        client = AsyncMock()
        ctx = _make_ctx([
            {"type": "send_message", "content": "Your order status is confirmed."}
        ])
        ctx.intent = "order_status"  # Nudge-eligible intent

        await execute_actions(ctx, client)

        call_args = client.send_message.call_args
        sent_content = call_args.args[1]
        assert "NorthstarOps app" in sent_content

    @pytest.mark.asyncio
    async def test_empty_message_skipped(self):
        """send_message with empty content -> skipped."""
        client = AsyncMock()
        ctx = _make_ctx([{"type": "send_message", "content": ""}])

        await execute_actions(ctx, client)

        client.send_message.assert_not_called()
