"""Tests for the pipeline orchestrator -- end-to-end with mocked layers."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch, MagicMock

import pytest

from src.domain.noise_filter import NoiseResult
from src.domain.pipeline import run_pipeline, EMERGENCY_MESSAGE
from src.models.guard_result import GuardResult
from tests.conftest import make_message_created_payload


@pytest.fixture(autouse=True)
def mock_redis_and_settings():
    """Prevent real Redis/Settings calls from inside run_pipeline.

    run_pipeline imports get_redis + get_settings inside its function body
    (local imports) for the conversation lock and stray-ack detection.
    Without mocking these, tests fail because:
      - Settings requires real env vars (now supplied by settings_env fixture,
        so Settings() itself succeeds, but...)
      - get_redis tries to open an actual Redis connection which is unavailable
        in unit tests.

    Patch both at the source module so all in-function imports resolve to mocks.
    The conversation lock mock returns truthy (claimed=True) so the lock check
    passes and the pipeline proceeds.
    """
    mock_redis = AsyncMock()
    mock_redis.set = AsyncMock(return_value=True)   # conv_lock claimed
    mock_redis.get = AsyncMock(return_value=None)    # not yet resolved/escalated
    mock_redis.delete = AsyncMock(return_value=1)

    with patch("src.config.redis.get_redis", return_value=mock_redis):
        yield


class TestPipeline:
    """Tests for the full message processing pipeline."""

    @pytest.mark.asyncio
    @patch("src.domain.pipeline.execute_actions")
    @patch("src.domain.pipeline.handle_llm")
    @patch("src.domain.pipeline.evaluate_guards")
    @patch("src.domain.pipeline.enrich")
    @patch("src.domain.pipeline.detect_noise")
    @patch("src.domain.pipeline.normalize")
    async def test_happy_path(
        self,
        mock_normalize,
        mock_noise,
        mock_enrich,
        mock_guards,
        mock_llm,
        mock_execute,
    ):
        """Normal message -> normalize -> enrich -> guards pass -> LLM -> execute."""
        mock_noise.return_value = NoiseResult(is_noise=False)

        client = AsyncMock()
        payload = make_message_created_payload()

        await run_pipeline(payload, client)

        mock_normalize.assert_called_once()
        mock_noise.assert_called_once()
        mock_enrich.assert_called_once()
        mock_guards.assert_called_once()
        mock_llm.assert_called_once()
        mock_execute.assert_called_once()

    @pytest.mark.asyncio
    @patch("src.domain.pipeline.detect_noise")
    @patch("src.domain.pipeline.normalize")
    async def test_noise_filtered_auto_resolves(
        self,
        mock_normalize,
        mock_noise,
    ):
        """Noise (CSAT) message -> auto-resolve, no LLM."""
        mock_noise.return_value = NoiseResult(
            is_noise=True, noise_type="csat", reason="CSAT response"
        )

        client = AsyncMock()
        payload = make_message_created_payload(content="Great")

        await run_pipeline(payload, client)

        client.resolve_conversation.assert_called_once()

    @pytest.mark.asyncio
    @patch("src.domain.pipeline.evaluate_guards")
    @patch("src.domain.pipeline.enrich")
    @patch("src.domain.pipeline.detect_noise")
    @patch("src.domain.pipeline.normalize")
    async def test_human_assigned_drops(
        self,
        mock_normalize,
        mock_noise,
        mock_enrich,
        mock_guards,
    ):
        """NEVER_INTERRUPT_HUMAN -> drop silently."""
        mock_noise.return_value = NoiseResult(is_noise=False)

        async def set_guards(ctx):
            ctx.guards = GuardResult(
                allowed=False,
                guard_name="NEVER_INTERRUPT_HUMAN",
            )
            # Pipeline checks `not ctx.guards.allowed` to decide whether to drop

        mock_guards.side_effect = set_guards

        client = AsyncMock()
        payload = make_message_created_payload(
            assignee={"id": 42, "type": "user"}
        )

        await run_pipeline(payload, client)

        # No message sent, no escalation
        client.send_message.assert_not_called()

    @pytest.mark.asyncio
    @patch("src.domain.pipeline.EscalationService")
    @patch("src.domain.pipeline.evaluate_guards")
    @patch("src.domain.pipeline.enrich")
    @patch("src.domain.pipeline.detect_noise")
    @patch("src.domain.pipeline.normalize")
    async def test_max_messages_auto_escalate(
        self,
        mock_normalize,
        mock_noise,
        mock_enrich,
        mock_guards,
        mock_esc_cls,
    ):
        """6+ bot messages -> auto-escalate without LLM."""
        mock_noise.return_value = NoiseResult(is_noise=False)

        async def set_guards_and_count(ctx):
            ctx.message_count = 6

        mock_guards.side_effect = set_guards_and_count

        mock_service = AsyncMock()
        mock_esc_cls.return_value = mock_service

        client = AsyncMock()
        payload = make_message_created_payload()

        await run_pipeline(payload, client)

        mock_service.escalate.assert_called_once()

    @pytest.mark.asyncio
    @patch("src.domain.pipeline.EscalationService")
    @patch("src.domain.pipeline.normalize")
    async def test_exception_triggers_emergency_fallback(
        self,
        mock_normalize,
        mock_esc_cls,
    ):
        """Unhandled exception -> emergency message + escalation."""
        mock_normalize.side_effect = RuntimeError("Unexpected error")

        mock_service = AsyncMock()
        mock_esc_cls.return_value = mock_service

        client = AsyncMock()
        payload = make_message_created_payload()

        await run_pipeline(payload, client)

        # Emergency message sent
        client.send_message.assert_called_once_with(7890, EMERGENCY_MESSAGE)
        # Force escalation called
        mock_service.force_escalate.assert_called_once_with(7890)
