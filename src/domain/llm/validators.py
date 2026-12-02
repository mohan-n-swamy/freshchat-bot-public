"""Post-LLM validation -- catch hallucinations and bad patterns.

Ported faithfully from freshchat-bot src/pipeline/llm-handler.ts.

Validators (run in order):
  1. NO_HALLUCINATION -- strip fabricated phone numbers, email addresses,
     and order IDs not present in the pipeline context.
  2. NO_EMPTY_PROMISES -- if the LLM message contains an empty-promise phrase
     but there is no matching escalate action, inject an escalate action.
  3. NO_CANNED_LOOP -- if bot is about to send ~the same message it sent
     last turn, force-escalate.
  4. AUTO_ESCALATE -- if bot has sent too many messages or asked too many
     clarifying questions, replace all actions with escalation.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from src.config.constants import (
    MAX_BOT_MESSAGES_BEFORE_ESCALATION,
    MAX_CLARIFYING_QUESTIONS,
)
from src.models.pipeline_context import PipelineContext
from src.utils.order_id import ORDER_ID_PATTERN

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 1. NO_HALLUCINATION -- ported from TS validateNoHallucination()
# ---------------------------------------------------------------------------

# Indian mobile phone pattern
_PHONE_PATTERN = re.compile(r"\b[6-9]\d{9}\b")

# Email pattern
_EMAIL_PATTERN = re.compile(
    r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
)

# Order ID pattern for hallucination check (city prefix + digits)
_ORDER_ID_PATTERN = re.compile(
    r"\b(?:BLR|HYD|DEL|MUM|NOA|NRL|GGN)\d+\b", re.IGNORECASE
)


def strip_hallucinations(
    message: str, ctx: PipelineContext
) -> tuple[str, bool]:
    """Strip fabricated phone numbers, emails, and order IDs from message.

    Returns (cleaned_message, was_mutated).
    Ported from TS validateNoHallucination().
    """
    mutated = False

    # Build known phone set from context
    known_phones: set[str] = set()
    if ctx.phone:
        # Extract 10-digit from E.164
        phone_10 = ctx.phone[-10:] if len(ctx.phone) >= 10 else ctx.phone
        known_phones.add(phone_10)
    # Also include phones from conversation history (customer-provided = not hallucinated)
    if hasattr(ctx, "conversation_history"):
        for msg_content in (getattr(ctx, "conversation_history", None) or []):
            if isinstance(msg_content, str):
                for p in _PHONE_PATTERN.findall(msg_content):
                    known_phones.add(p)
    # Also check current message
    if ctx.message_content:
        for p in _PHONE_PATTERN.findall(ctx.message_content):
            known_phones.add(p)

    # Build known order IDs
    known_order_ids: set[str] = set()
    if ctx.order_id:
        known_order_ids.add(ctx.order_id.upper())
    if ctx.active_order:
        for key in ("request_id", "requestId", "order_id", "orderId"):
            oid = ctx.active_order.get(key, "")
            if oid:
                known_order_ids.add(str(oid).upper())
        for po in ctx.active_order.get("orders", []):
            oid = po.get("order_id") or po.get("orderId", "")
            if oid:
                known_order_ids.add(str(oid).upper())
    for order in ctx.orders:
        for key in ("request_id", "requestId", "order_id", "orderId"):
            oid = order.get(key, "")
            if oid:
                known_order_ids.add(str(oid).upper())

    # Strip unknown phone numbers
    for match in _PHONE_PATTERN.findall(message):
        if match not in known_phones:
            logger.warning(
                "llm-handler: hallucinated phone number stripped: %s "
                "(conversation=%d)",
                match,
                ctx.conversation_id,
            )
            message = message.replace(match, "[phone number]")
            mutated = True

    # Strip unknown email addresses (allow @phone.ops.example.org)
    for match in _EMAIL_PATTERN.findall(message):
        if not match.endswith("@phone.ops.example.org"):
            logger.warning(
                "llm-handler: hallucinated email stripped: %s "
                "(conversation=%d)",
                match,
                ctx.conversation_id,
            )
            message = message.replace(match, "[contact]")
            mutated = True

    # Strip unknown order IDs
    for match in _ORDER_ID_PATTERN.findall(message):
        if match.upper() not in known_order_ids:
            logger.warning(
                "llm-handler: hallucinated order ID stripped: %s "
                "(conversation=%d)",
                match,
                ctx.conversation_id,
            )
            message = message.replace(match, "[order ID]")
            mutated = True

    return message, mutated


# ---------------------------------------------------------------------------
# 2. NO_EMPTY_PROMISES -- ported from TS validateNoEmptyPromises()
# ---------------------------------------------------------------------------

# Exact phrases from the TS bot (all 35+ phrases)
EMPTY_PROMISE_PHRASES: list[str] = [
    "let me connect you",
    "connect you with",
    "transfer you to",
    "I'll take care",
    "I'll let someone know",
    "I'll ensure",
    "I will handle",
    "I will take care",
    "I will let someone know",
    "I will ensure",
    "I'll look into",
    "I will look into",
    "I've flagged",
    "I have flagged",
    "flagged with our",
    "flagged with the",
    "someone will reach out",
    "team will reach out",
    "will get back to you",
    "I'll get back",
    "I will get back",
    "I've notified",
    "I have notified",
    "I've informed",
    "I have informed",
    "I've raised",
    "I have raised",
    "I've escalated",
    "I have escalated",
    "I'll pass this on",
    "I will pass this on",
    "I'll share this with",
    "I will share this with",
    "our team will contact",
    "someone from our team will",
    "I'll arrange",
    "I will arrange",
]


def check_empty_promises(
    message: str,
    has_escalate_action: bool,
) -> bool:
    """Check if message contains an empty-promise phrase without backing escalation.

    Returns True if an escalate action should be injected.
    """
    if has_escalate_action:
        return False  # Promise is backed

    msg_lower = message.lower()
    return any(
        phrase.lower() in msg_lower for phrase in EMPTY_PROMISE_PHRASES
    )


# ---------------------------------------------------------------------------
# 3. NO_CANNED_LOOP -- ported from TS validateNoCannedLoop()
# ---------------------------------------------------------------------------

def _normalize_for_loop_check(s: str) -> str:
    """Normalize a message for loop comparison.

    Ported from TS normalizeForLoopCheck():
    lowercase, strip HTML, strip order IDs and phone numbers, collapse
    whitespace, drop everything except alphanumeric + spaces.
    """
    result = s.lower()
    result = re.sub(r"<[^>]+>", " ", result)  # strip HTML tags
    result = re.sub(
        r"\[(?:order id|phone number|contact)\]", "xxxxx", result, flags=re.IGNORECASE
    )
    result = re.sub(
        r"\b(?:blr|hyd|del|mum|noa|nrl|ggn)\d+\b", "xxxxx", result
    )
    result = re.sub(r"\b[6-9]\d{9}\b", "xxxxx", result)
    result = re.sub(r"\u20b9\s*\d+", "xxxxx", result)  # strip amounts
    result = re.sub(r"[^a-z0-9\s]", " ", result)
    result = re.sub(r"\s+", " ", result)
    return result.strip()


def _texts_are_canned_match(a: str, b: str) -> bool:
    """Compare two normalized strings for canned reply similarity.

    Ported from TS textsAreCannedMatch().
    """
    if not a or not b:
        return False
    if a == b:
        return True
    shorter = a if len(a) < len(b) else b
    longer = b if len(a) < len(b) else a
    if len(shorter) < 20:
        return False
    len_ratio = len(shorter) / len(longer)
    return len_ratio > 0.9 and longer.startswith(shorter)


def check_canned_loop(
    proposed_message: str,
    previous_bot_messages: list[str],
) -> bool:
    """Detect a canned loop: bot about to send ~same message as last 2 turns.

    Need at least 2 prior bot turns to detect -- a single repeat is fine.
    If 2+ prior turns match the proposed reply, it's a loop.

    Ported from TS validateNoCannedLoop().
    """
    if len(previous_bot_messages) < 2:
        return False

    proposed_norm = _normalize_for_loop_check(proposed_message)
    if len(proposed_norm) < 20:
        return False  # too short to judge

    recent = previous_bot_messages[-2:]
    matches = sum(
        1
        for b in recent
        if _texts_are_canned_match(_normalize_for_loop_check(b), proposed_norm)
    )

    # Two prior turns match = canned loop
    return matches >= 2


# ---------------------------------------------------------------------------
# 4. AUTO_ESCALATE -- ported from TS applyAutoEscalateCheck()
# ---------------------------------------------------------------------------

# Patterns that indicate the bot is asking a clarifying question
CLARIFYING_PATTERNS: list[str] = [
    "could you clarify",
    "could you tell me",
    "could you share",
    "could you provide",
    "can you clarify",
    "can you tell me",
    "can you share",
    "can you provide",
    "which order",
    "which patient",
    "which test",
    "what is your",
    "what's your",
    "do you mean",
    "did you mean",
    "are you referring to",
    "i need to understand",
    "could you confirm",
    "can you confirm",
]


def is_clarifying_question(message: str) -> bool:
    """Check if message is a clarifying question (not delivering info)."""
    lower = message.lower()
    return any(p in lower for p in CLARIFYING_PATTERNS) and "?" in lower


# ---------------------------------------------------------------------------
# Combined validation result
# ---------------------------------------------------------------------------

@dataclass
class ValidationResult:
    """Result of post-LLM validation."""

    valid: bool
    issues: list[str] = field(default_factory=list)
    should_escalate: bool = False
    cleaned_message: str = ""


def validate_llm_response(
    response_text: str,
    ctx: PipelineContext,
    previous_responses: list[str] | None = None,
) -> ValidationResult:
    """Run all post-LLM validators.

    Args:
        response_text: LLM-generated response text.
        ctx: Pipeline context.
        previous_responses: Recent bot responses for loop detection.

    Returns:
        ValidationResult with issues found.
    """
    issues: list[str] = []
    should_escalate = False

    # 1. Strip hallucinations
    cleaned, was_hallucinated = strip_hallucinations(response_text, ctx)
    if was_hallucinated:
        issues.append("Hallucinated data stripped from response")

    # 2. Check empty promises (no escalate action backing)
    # Caller should check this against the actions list
    if check_empty_promises(cleaned, has_escalate_action=False):
        issues.append("Empty promise detected without backing escalate action")
        should_escalate = True

    # 3. Canned loop detection
    if previous_responses and check_canned_loop(cleaned, previous_responses):
        issues.append(
            "Canned response loop detected -- bot repeating same reply"
        )
        should_escalate = True

    if issues:
        logger.warning(
            "LLM validation issues (conversation=%d): %s",
            ctx.conversation_id,
            "; ".join(issues),
        )

    return ValidationResult(
        valid=len(issues) == 0,
        issues=issues,
        should_escalate=should_escalate,
        cleaned_message=cleaned,
    )
