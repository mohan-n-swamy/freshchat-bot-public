"""Tests for escalation service -- dedup, operating hours, routing."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.domain.escalation.routing import route_escalation
from src.domain.escalation.service import EscalationService
from src.domain.intents.taxonomy import Intent
from src.models.pipeline_context import PipelineContext


def _make_ctx(
    intent: str = "catch_all",
    conversation_id: int = 7890,
) -> PipelineContext:
    """Helper to create a PipelineContext for escalation tests."""
    ctx = PipelineContext(
        conversation_id=conversation_id,
        phone="+919876543210",
        phone_10="9876543210",
        sender_name="Test User",
        contact_id=1,
        message_content="I need help",
        message_id=1,
        conversation_status="pending",
    )
    ctx.intent = intent
    ctx.active_order = {
        "order_id": "BLR1234567",
        "status": "confirmed",
    }
    ctx.crm_contact = {"id": "CRM123"}
    return ctx


# --- Routing ---


class TestRouting:
    """Tests for team routing based on intent."""

    def test_new_booking_inside_sales(self):
        assert route_escalation(Intent.NEW_BOOKING) == "inside_sales"

    def test_test_pricing_inside_sales(self):
        assert route_escalation(Intent.TEST_PRICING) == "inside_sales"

    def test_package_suggestion_inside_sales(self):
        assert route_escalation(Intent.PACKAGE_SUGGESTION) == "inside_sales"

    def test_serviceability_inside_sales(self):
        assert route_escalation(Intent.SERVICEABILITY) == "inside_sales"

    def test_priority_tier_inside_sales(self):
        assert route_escalation(Intent.VIP_MEMBERSHIP) == "inside_sales"

    def test_report_query_central_support(self):
        assert route_escalation(Intent.REPORT_QUERY) == "central_support"

    def test_complaint_central_support(self):
        assert route_escalation(Intent.COMPLAINT) == "central_support"

    def test_cancel_central_support(self):
        assert route_escalation(Intent.CANCEL) == "central_support"

    def test_string_intent_routing(self):
        assert route_escalation("new_booking") == "inside_sales"
        assert route_escalation("complaint") == "central_support"

    def test_unknown_intent_central_support(self):
        assert route_escalation("unknown_intent") == "central_support"


# --- Escalation service ---


class TestEscalationService:
    """Tests for the escalation service."""

    @pytest.mark.asyncio
    @patch("src.domain.escalation.service.get_redis")
    @patch("src.domain.escalation.service.get_settings")
    async def test_dedup_skips_second_escalation(
        self, mock_settings, mock_get_redis
    ):
        """Second escalation within TTL -> skipped."""
        mock_redis = AsyncMock()
        # get() returns truthy value -> already-escalated dedup key exists
        mock_redis.get = AsyncMock(return_value=b"1")
        mock_redis.set = AsyncMock(return_value=None)  # NX=True, key exists -> None
        mock_get_redis.return_value = mock_redis

        settings = MagicMock()
        settings.redis_url = "redis://localhost"
        settings.crm_api_base = "https://crm.test"
        settings.oms_api_base = "https://oms.test"
        settings.inside_sales_team_id = 2
        settings.central_support_team_id = 1
        mock_settings.return_value = settings

        client = AsyncMock()
        service = EscalationService(client)
        result = await service.escalate(_make_ctx())

        assert result is False
        client.send_message.assert_not_called()

    @pytest.mark.asyncio
    @patch("src.domain.escalation.service.get_redis")
    @patch("src.domain.escalation.service.get_settings")
    @patch("src.domain.escalation.service.EscalationService._is_within_operating_hours")
    @pytest.mark.skip(
        reason="Outside-hours message+resolve behavior not yet ported from TS "
        "(lands in B-3 re-port R3). Current code returns False silently."
    )
    async def test_outside_hours_resolves(
        self, mock_hours, mock_settings, mock_get_redis
    ):
        """Outside operating hours -> message sent and resolved."""
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)  # not yet escalated
        mock_redis.set = AsyncMock(return_value=True)  # NX succeeded
        mock_get_redis.return_value = mock_redis
        mock_hours.return_value = False

        settings = MagicMock()
        settings.redis_url = "redis://localhost"
        mock_settings.return_value = settings

        client = AsyncMock()
        service = EscalationService(client)
        result = await service.escalate(_make_ctx())

        assert result is False
        client.send_message.assert_called_once()
        client.resolve_conversation.assert_called_once()

    @pytest.mark.asyncio
    @patch("src.domain.escalation.service.get_redis")
    @patch("src.domain.escalation.service.get_settings")
    @patch("src.domain.escalation.service.EscalationService._is_within_operating_hours")
    async def test_within_hours_assigns_correct_team(
        self, mock_hours, mock_settings, mock_get_redis
    ):
        """Within operating hours -> assigns to correct team."""
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)  # not yet escalated
        mock_redis.set = AsyncMock(return_value=True)  # NX claim succeeds
        mock_get_redis.return_value = mock_redis
        mock_hours.return_value = True

        settings = MagicMock()
        settings.redis_url = "redis://localhost"
        settings.crm_api_base = "https://crm.test"
        settings.oms_api_base = "https://oms.test"
        settings.inside_sales_team_id = 2
        settings.central_support_team_id = 1
        mock_settings.return_value = settings

        client = AsyncMock()
        service = EscalationService(client)

        # Test Central Support routing (complaint intent)
        ctx = _make_ctx(intent="complaint")
        result = await service.escalate(ctx)

        assert result is True
        client.assign_conversation.assert_called_once_with(
            7890, team_id=1  # central_support_team_id
        )
        client.update_conversation.assert_called_once_with(
            7890, status="open"
        )

    @pytest.mark.asyncio
    @patch("src.domain.escalation.service.get_redis")
    @patch("src.domain.escalation.service.get_settings")
    @patch("src.domain.escalation.service.EscalationService._is_within_operating_hours")
    async def test_inside_sales_routing(
        self, mock_hours, mock_settings, mock_get_redis
    ):
        """Inside Sales intent -> routes to Inside Sales team."""
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)  # not yet escalated
        mock_redis.set = AsyncMock(return_value=True)  # NX claim succeeds
        mock_get_redis.return_value = mock_redis
        mock_hours.return_value = True

        settings = MagicMock()
        settings.redis_url = "redis://localhost"
        settings.crm_api_base = "https://crm.test"
        settings.oms_api_base = "https://oms.test"
        settings.inside_sales_team_id = 2
        settings.central_support_team_id = 1
        mock_settings.return_value = settings

        client = AsyncMock()
        service = EscalationService(client)

        ctx = _make_ctx(intent="new_booking")
        result = await service.escalate(ctx)

        assert result is True
        client.assign_conversation.assert_called_once_with(
            7890, team_id=2  # inside_sales_team_id
        )

    @pytest.mark.asyncio
    @patch("src.domain.escalation.service.get_redis")
    @patch("src.domain.escalation.service.get_settings")
    @patch("src.domain.escalation.service.EscalationService._is_within_operating_hours")
    async def test_private_note_with_oms_link(
        self, mock_hours, mock_settings, mock_get_redis
    ):
        """Escalation sends a private note with OMS and CRM links."""
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)  # not yet escalated
        mock_redis.set = AsyncMock(return_value=True)  # NX claim succeeds
        mock_get_redis.return_value = mock_redis
        mock_hours.return_value = True

        settings = MagicMock()
        settings.redis_url = "redis://localhost"
        settings.crm_api_base = "https://crm.ops.example.org/api"
        settings.oms_api_base = "https://oms.ops.example.org/api"
        settings.inside_sales_team_id = 2
        settings.central_support_team_id = 1
        mock_settings.return_value = settings

        client = AsyncMock()
        service = EscalationService(client)

        ctx = _make_ctx()
        await service.escalate(ctx)

        # Check that a private note was sent
        private_note_calls = [
            call for call in client.send_message.call_args_list
            if call.kwargs.get("private") or (len(call.args) > 2 and call.args[2])
        ]
        assert len(private_note_calls) > 0
