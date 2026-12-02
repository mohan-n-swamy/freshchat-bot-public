"""Tests for noise filter -- CSAT patterns, bot echo, stray ACK.

Tests align with the production CSAT_PATTERNS, STRAY_ACK_PATTERNS, and BOT_ECHO
from src/config/constants.py (ported from freshchat-bot constants.ts).
"""

from __future__ import annotations

import pytest

from src.config.constants import BOT_ECHO
from src.domain.noise_filter import detect_noise
from src.models.pipeline_context import PipelineContext


def _make_ctx(content: str) -> PipelineContext:
    """Helper to create a PipelineContext with specific message content."""
    return PipelineContext(
        conversation_id=1,
        phone="+919876543210",
        phone_10="9876543210",
        sender_name="Test User",
        contact_id=1,
        message_content=content,
        message_id=1,
        conversation_status="pending",
    )


# --- Bot echo ---


@pytest.mark.asyncio
async def test_bot_echo_detected():
    """Bot's own greeting artifact is noise."""
    result = await detect_noise(_make_ctx(BOT_ECHO))
    assert result.is_noise
    assert result.noise_type == "bot_echo"


@pytest.mark.asyncio
async def test_bot_echo_case_sensitive():
    """Bot echo is case-sensitive exact match."""
    result = await detect_noise(_make_ctx(BOT_ECHO.lower()))
    # Should NOT match if case differs
    assert not result.is_noise or result.noise_type != "bot_echo"


# --- CSAT patterns (exact match, case-insensitive) ---


@pytest.mark.asyncio
async def test_csat_it_was_good():
    result = await detect_noise(_make_ctx("it was good"))
    assert result.is_noise
    assert result.noise_type == "csat"


@pytest.mark.asyncio
async def test_csat_it_was_okay():
    result = await detect_noise(_make_ctx("it was okay"))
    assert result.is_noise
    assert result.noise_type == "csat"


@pytest.mark.asyncio
async def test_csat_i_am_unhappy():
    result = await detect_noise(_make_ctx("I am unhappy"))
    assert result.is_noise
    assert result.noise_type == "csat"


@pytest.mark.asyncio
async def test_csat_rating():
    result = await detect_noise(_make_ctx("rating"))
    assert result.is_noise
    assert result.noise_type == "csat"


@pytest.mark.asyncio
async def test_csat_resolved():
    result = await detect_noise(_make_ctx("resolved"))
    assert result.is_noise
    assert result.noise_type == "csat"


@pytest.mark.asyncio
async def test_csat_case_insensitive():
    """CSAT matching is case-insensitive."""
    result = await detect_noise(_make_ctx("IT WAS GOOD"))
    assert result.is_noise
    assert result.noise_type == "csat"


@pytest.mark.asyncio
async def test_csat_not_substring():
    """CSAT is exact match -- substring of a real message should NOT match."""
    result = await detect_noise(
        _make_ctx("I want to know if it was good quality")
    )
    assert not result.is_noise


# --- Normal messages NOT filtered ---


@pytest.mark.asyncio
async def test_normal_message_not_filtered():
    result = await detect_noise(_make_ctx("Where is my report for BLR1234567?"))
    assert not result.is_noise


@pytest.mark.asyncio
async def test_question_not_filtered():
    result = await detect_noise(_make_ctx("Can I reschedule my appointment?"))
    assert not result.is_noise


@pytest.mark.asyncio
async def test_long_message_not_filtered():
    """Long message containing CSAT substring should NOT be filtered."""
    result = await detect_noise(
        _make_ctx("I have been waiting for 3 days and my report is still not ready.")
    )
    assert not result.is_noise


@pytest.mark.asyncio
async def test_ok_alone_not_csat():
    """'ok' alone is NOT in CSAT_PATTERNS (removed because it substring-matched 'book')."""
    result = await detect_noise(_make_ctx("ok"))
    # Should NOT be caught as CSAT (it's not in the list)
    # Without minutes_since_resolve, stray_ack won't fire either
    assert not result.is_noise


# --- Stray ACK ---


@pytest.mark.asyncio
async def test_stray_ack_ok_thanks_within_window():
    """'ok thanks' matches STRAY_ACK_PATTERNS within resolve window."""
    result = await detect_noise(_make_ctx("ok thanks"), minutes_since_resolve=10.0)
    assert result.is_noise
    assert result.noise_type == "stray_ack"


@pytest.mark.asyncio
async def test_stray_ack_got_it_within_window():
    result = await detect_noise(_make_ctx("got it"), minutes_since_resolve=5.0)
    assert result.is_noise
    assert result.noise_type == "stray_ack"


@pytest.mark.asyncio
async def test_stray_ack_thank_you_within_window():
    result = await detect_noise(_make_ctx("thank you"), minutes_since_resolve=30.0)
    assert result.is_noise
    assert result.noise_type == "stray_ack"


@pytest.mark.asyncio
async def test_stray_ack_okay_within_window():
    result = await detect_noise(_make_ctx("okay"), minutes_since_resolve=15.0)
    assert result.is_noise
    assert result.noise_type == "stray_ack"


@pytest.mark.asyncio
async def test_stray_ack_thanks_within_window():
    result = await detect_noise(_make_ctx("thanks"), minutes_since_resolve=5.0)
    assert result.is_noise
    assert result.noise_type == "stray_ack"


@pytest.mark.asyncio
async def test_stray_ack_outside_window():
    """ACK outside 60-minute window should NOT be filtered as stray_ack."""
    result = await detect_noise(_make_ctx("got it"), minutes_since_resolve=120.0)
    assert not result.is_noise


@pytest.mark.asyncio
async def test_stray_ack_no_resolve_info():
    """Without resolve time info, stray ACK check is skipped."""
    result = await detect_noise(_make_ctx("got it"), minutes_since_resolve=None)
    assert not result.is_noise


# --- Empty message ---


@pytest.mark.asyncio
async def test_empty_message():
    result = await detect_noise(_make_ctx(""))
    assert result.is_noise
    assert result.noise_type == "empty"


@pytest.mark.asyncio
async def test_whitespace_only():
    result = await detect_noise(_make_ctx("   "))
    assert result.is_noise
    assert result.noise_type == "empty"
