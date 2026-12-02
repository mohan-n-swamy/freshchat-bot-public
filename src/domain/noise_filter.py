"""Noise filter -- detect messages that should auto-resolve without LLM.

Ported faithfully from freshchat-bot src/pipeline/noise-filter.ts.

Noise types (checked in order of cheapest -> most expensive):
  1. bot_echo  -- message exactly matches the bot's greeting artifact
  2. csat      -- message matches any CSAT survey pattern (EXACT, case-insensitive)
  3. stray_ack -- message matches an ACK and the conversation was recently resolved

IMPORTANT: CSAT patterns are EXACT string matches, NOT substrings.
"ok" was removed from CSAT in the TS bot because it substring-matched "book",
"look", etc. and silently killed real messages.  Do NOT add broad words here.

If noise is detected the pipeline resolves the conversation silently (no
customer-visible message) and sets a Redis key so stray_ack detection works
for subsequent messages.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from src.config.constants import (
    BOT_ECHO,
    CSAT_PATTERNS,
    REOPEN_WINDOW_MINUTES,
    STRAY_ACK_PATTERNS,
)
from src.models.pipeline_context import PipelineContext

logger = logging.getLogger(__name__)


@dataclass
class NoiseResult:
    """Result of noise detection."""

    is_noise: bool
    noise_type: str = ""  # "bot_echo", "csat", "stray_ack", "empty"
    reason: str = ""


def _is_bot_echo(text: str) -> bool:
    """Check if message exactly matches the bot's greeting artifact.

    Ported from TS: `if (text === BOT_ECHO)` -- exact match, case-sensitive.
    """
    return text == BOT_ECHO


def _is_csat(text: str) -> bool:
    """Check if message is a CSAT survey pattern.

    EXACT match only (case-insensitive) -- NOT substring.
    This is critical: substring match killed real messages in earlier versions.
    """
    lower = text.lower()
    return any(p.lower() == lower for p in CSAT_PATTERNS)


def _is_stray_ack(
    text: str,
    minutes_since_resolve: float | None,
) -> bool:
    """Check if message is a polite ACK after recent conversation resolve.

    Ported from TS: exact match (case-insensitive) against STRAY_ACK_PATTERNS,
    gated on whether the conversation was resolved within REOPEN_WINDOW_MINUTES.

    Args:
        text: Message text (already stripped).
        minutes_since_resolve: Minutes since conversation was last resolved.
            None if never resolved or unknown.
    """
    if minutes_since_resolve is None:
        return False
    if minutes_since_resolve > REOPEN_WINDOW_MINUTES:
        return False

    lower = text.lower()
    return any(p.lower() == lower for p in STRAY_ACK_PATTERNS)


async def detect_noise(
    ctx: PipelineContext,
    minutes_since_resolve: float | None = None,
) -> NoiseResult:
    """Run all noise detection checks in order.

    Order matches TS: bot_echo -> csat -> stray_ack (cheapest first).

    Args:
        ctx: Pipeline context with message content.
        minutes_since_resolve: Minutes since last resolve (None if unknown).
            In the full pipeline this comes from Redis `resolved:{conversation_id}`.

    Returns:
        NoiseResult indicating whether to skip LLM processing.
    """
    text = ctx.message_content.strip()

    # Empty message -- shouldn't reach here, but defense-in-depth
    if not text:
        return NoiseResult(
            is_noise=True,
            noise_type="empty",
            reason="Empty message content",
        )

    # 1. Bot echo -- exact match, case-sensitive
    if _is_bot_echo(text):
        logger.debug(
            "noiseFilter: bot_echo detected (conversation=%d)",
            ctx.conversation_id,
        )
        return NoiseResult(
            is_noise=True,
            noise_type="bot_echo",
            reason="Bot echo message",
        )

    # 2. CSAT patterns -- exact match only, NOT substring
    if _is_csat(text):
        logger.info(
            "noiseFilter: csat detected (conversation=%d, text='%s')",
            ctx.conversation_id,
            text,
        )
        return NoiseResult(
            is_noise=True,
            noise_type="csat",
            reason=f"CSAT/survey response: '{text}'",
        )

    # 3. Stray ACK after recent resolution
    if _is_stray_ack(text, minutes_since_resolve):
        logger.info(
            "noiseFilter: stray_ack after resolution (conversation=%d, text='%s')",
            ctx.conversation_id,
            text,
        )
        return NoiseResult(
            is_noise=True,
            noise_type="stray_ack",
            reason=f"Stray ACK '{text}' within {REOPEN_WINDOW_MINUTES}m of resolve",
        )

    return NoiseResult(is_noise=False)
