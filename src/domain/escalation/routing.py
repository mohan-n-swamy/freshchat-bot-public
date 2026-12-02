"""Team routing -- Inside Sales vs Central Support based on intent.

Ported faithfully from freshchat-bot src/pipeline/action-executor.ts.

Inside Sales handles EXACTLY these intents:
  - test_pricing
  - new_booking
  - package_suggestion

Central Support handles everything else.

IMPORTANT: The TS bot also has a fallback -- if intent is catch_all but
conversation history shows IS-related keywords (book, pricing, package, etc.),
route to Inside Sales anyway.  This catches cases where the LLM loses intent
context on follow-up messages.
"""

from __future__ import annotations

import re

from src.config.constants import INSIDE_SALES_INTENTS

# Keywords in conversation history that suggest Inside Sales context
# Ported from TS: IS_CONTEXT_KEYWORDS regex
_IS_CONTEXT_KEYWORDS = re.compile(
    r"\b(book|pricing|price|test.*book|package|booking team|inside sales)\b",
    re.IGNORECASE,
)


def route_escalation(
    intent: str,
    conversation_history: list[dict[str, str]] | None = None,
) -> str:
    """Determine which team handles the escalation.

    Args:
        intent: Customer intent string (e.g. "test_pricing", "catch_all").
        conversation_history: Recent conversation messages for fallback
            routing.  Each dict has 'role' and 'content' keys.

    Returns:
        Team name: 'inside_sales' or 'central_support'.
    """
    if intent in INSIDE_SALES_INTENTS:
        return "inside_sales"

    # Fallback: if intent is catch_all but conversation history shows IS
    # context, route to IS.  This catches cases where the LLM loses intent
    # context on follow-up messages.
    if intent == "catch_all" and conversation_history:
        bot_messages = " ".join(
            msg.get("content", "")
            for msg in conversation_history
            if msg.get("role") == "assistant"
        )
        if _IS_CONTEXT_KEYWORDS.search(bot_messages):
            return "inside_sales"

    return "central_support"
