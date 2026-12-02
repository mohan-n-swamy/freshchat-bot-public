"""Action executor -- execute the action plan produced by the LLM handler.

Ported faithfully from freshchat-bot src/pipeline/action-executor.ts.

Action types:
  - send_message: POST message to conversation (outgoing, non-private)
  - send_private_note: POST message with private=True (NEVER leaks to customer)
  - escalate: call escalation service
  - resolve: PATCH conversation status to resolved + Redis TTL key

Critical behaviors ported from TS:
  1. APP_NUDGE injection before terminal actions (escalate/resolve)
  2. Off-hours pre-check: if actions include escalate but outside hours,
     replace escalation with off-hours message
  3. send_message failure aborts remaining actions (prevents silent resolve)
  4. Escalation blocked -> outcome is 'responded' not 'escalated'
  5. Clarifying question counting for auto-escalation threshold
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from src.config.constants import (
    OPERATING_HOURS_END,
    OPERATING_HOURS_START,
    REOPEN_WINDOW_MINUTES,
    app_nudge,
)
from src.config.redis import get_redis
from src.config.settings import get_settings
from src.domain.actions.app_nudge import inject_app_nudge
from src.domain.escalation.service import EscalationService
from src.domain.llm.validators import CLARIFYING_PATTERNS, is_clarifying_question

if TYPE_CHECKING:
    from src.chatwoot_client.client import ChatwootClient

from src.models.pipeline_context import PipelineContext

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Off-hours pre-check
# ---------------------------------------------------------------------------

def _precheck_offhours(
    actions: list[dict[str, Any]],
    ctx: PipelineContext,
) -> list[dict[str, Any]]:
    """If actions include escalate but we're outside operating hours,
    replace the escalation with an off-hours message.

    Prevents "Let me connect you" -> silent failure -> customer left hanging.
    Ported from TS action-executor PRE-CHECK.
    """
    has_escalate = any(a.get("type") == "escalate" for a in actions)
    if not has_escalate or ctx.guards.can_escalate:
        return actions

    logger.warning(
        "[ActionExecutor] Pre-check: escalation will fail (outside hours) "
        "-- replacing with off-hours message (conversation=%d)",
        ctx.conversation_id,
    )

    # Keep existing send_message actions (may contain report links, data),
    # strip escalate/private_note, append off-hours notice.
    data_messages = [a for a in actions if a.get("type") == "send_message"]
    has_resolve = any(a.get("type") == "resolve" for a in actions)

    off_hours_msg = (
        "The escalation team who can help you is currently unavailable. "
        f"They will be available between {OPERATING_HOURS_START} and "
        f"{OPERATING_HOURS_END} IST -- please message us then.\n\n"
        + app_nudge(ctx.sender_name)
    )

    result = [
        *data_messages,
        {"type": "send_message", "content": off_hours_msg},
    ]
    if has_resolve:
        result.append({"type": "resolve"})
    return result


# ---------------------------------------------------------------------------
# Outcome derivation
# ---------------------------------------------------------------------------

def _derive_outcome(actions: list[dict[str, Any]]) -> str:
    """Derive the pipeline outcome from action types.

    Ported from TS deriveOutcome().
    """
    types = {a.get("type") for a in actions}
    if "escalate" in types:
        return "escalated"
    if "resolve" in types:
        return "bot_resolved"
    if "send_message" in types or "send_private_note" in types:
        return "responded"
    return "no_op"


# ---------------------------------------------------------------------------
# Main executor
# ---------------------------------------------------------------------------

async def execute_actions(
    ctx: PipelineContext, client: ChatwootClient
) -> None:
    """Execute all actions in the pipeline context's action plan.

    Ported from TS executeActions(). Key behaviors:
    - APP_NUDGE injection before terminal actions
    - Off-hours pre-check replaces escalation with off-hours message
    - send_message failure aborts remaining actions
    - Tracks escalation success to derive accurate outcome

    Args:
        ctx: Pipeline context with actions list.
        client: ChatwootClient for API calls.
    """
    if not ctx.actions:
        logger.info(
            "[ActionExecutor] No actions to execute (conversation=%d)",
            ctx.conversation_id,
        )
        return

    # PRE-CHECK: off-hours escalation replacement
    actions = _precheck_offhours(ctx.actions, ctx)

    # Inject APP_NUDGE before terminal actions
    actions = inject_app_nudge(actions, ctx.sender_name)

    escalation_succeeded = False
    settings = get_settings()

    for i, action in enumerate(actions):
        action_type = action.get("type", "")

        try:
            if action_type == "send_message":
                content = action.get("content", "") or action.get("message", "")
                if not content or not content.strip():
                    logger.warning(
                        "[ActionExecutor] send_message with empty content "
                        "-- skipping (conversation=%d)",
                        ctx.conversation_id,
                    )
                    continue

                logger.info(
                    "[ActionExecutor] Sending message (conversation=%d)",
                    ctx.conversation_id,
                )
                await client.send_message(ctx.conversation_id, content)

                # Track bot message count and clarifying questions in Redis
                try:
                    redis = await get_redis(settings.redis_url)
                    count_key = f"conv:{ctx.conversation_id}:botMsgCount"
                    await redis.incr(count_key)
                    await redis.expire(count_key, 7200)  # 2 hours

                    if is_clarifying_question(content):
                        clarify_key = f"conv:{ctx.conversation_id}:clarifyCount"
                        await redis.incr(clarify_key)
                        await redis.expire(clarify_key, 7200)
                except Exception:
                    logger.exception(
                        "[ActionExecutor] Failed to track message count "
                        "(conversation=%d)",
                        ctx.conversation_id,
                    )

            elif action_type == "escalate":
                logger.info(
                    "[ActionExecutor] Escalating (conversation=%d)",
                    ctx.conversation_id,
                )
                service = EscalationService(client)
                escalation_succeeded = await service.escalate(
                    ctx,
                    reason=action.get("reason", ""),
                    private_note=action.get("private_note", ""),
                )
                if not escalation_succeeded:
                    logger.warning(
                        "[ActionExecutor] Escalation blocked "
                        "(conversation=%d)",
                        ctx.conversation_id,
                    )

            elif action_type == "resolve":
                logger.info(
                    "[ActionExecutor] Resolving (conversation=%d)",
                    ctx.conversation_id,
                )
                await client.resolve_conversation(ctx.conversation_id)

                # Set Redis resolved key for stray_ack detection and reopen
                try:
                    redis = await get_redis(settings.redis_url)
                    resolved_key = f"resolved:{ctx.conversation_id}"
                    ttl = REOPEN_WINDOW_MINUTES * 60
                    await redis.set(
                        resolved_key,
                        str(int(__import__("time").time())),
                        ex=ttl,
                    )

                    # Write prevSummary for reopen context
                    intent = ctx.intent or "unknown"
                    order_info = ""
                    if ctx.active_order:
                        oid = (
                            ctx.active_order.get("request_id")
                            or ctx.active_order.get("order_id", "")
                        )
                        if oid:
                            order_info = f" (order {oid})"
                    summary = (
                        f"Resolved: {intent}{order_info}. "
                        f"{ctx.sender_name or 'Customer'} was helped "
                        f"with {intent.replace('_', ' ')}."
                    )
                    summary_key = f"conv:{ctx.conversation_id}:prevSummary"
                    await redis.set(summary_key, summary, ex=ttl)
                except Exception:
                    logger.exception(
                        "[ActionExecutor] Failed to set resolved key "
                        "(conversation=%d)",
                        ctx.conversation_id,
                    )

            elif action_type == "send_private_note":
                note = (
                    action.get("private_note", "")
                    or action.get("privateNote", "")
                    or action.get("content", "")
                )
                if not note or not note.strip():
                    logger.warning(
                        "[ActionExecutor] send_private_note with empty note "
                        "-- skipping (conversation=%d)",
                        ctx.conversation_id,
                    )
                    continue
                logger.info(
                    "[ActionExecutor] Sending private note (conversation=%d)",
                    ctx.conversation_id,
                )
                # CRITICAL: private=True -- NEVER leaks to customer
                await client.send_message(
                    ctx.conversation_id, note, private=True
                )

            elif action_type == "update_contact":
                custom_attributes = action.get("custom_attributes", {})
                logger.info(
                    "[ActionExecutor] Updating contact (conversation=%d, "
                    "contact_id=%d, attrs=%s)",
                    ctx.conversation_id,
                    ctx.contact_id,
                    custom_attributes,
                )
                await client.update_contact(
                    ctx.contact_id, custom_attributes=custom_attributes
                )

            else:
                logger.warning(
                    "[ActionExecutor] Unknown action type '%s' "
                    "(conversation=%d, %d/%d)",
                    action_type,
                    ctx.conversation_id,
                    i + 1,
                    len(actions),
                )

        except Exception:
            logger.exception(
                "[ActionExecutor] Action failed: %s (conversation=%d, %d/%d)",
                action_type,
                ctx.conversation_id,
                i + 1,
                len(actions),
            )

            # If send_message failed, do NOT execute a subsequent resolve --
            # the customer got no response and closing the conversation would
            # leave them in limbo.
            if action_type == "send_message":
                logger.warning(
                    "[ActionExecutor] send_message failed -- aborting "
                    "remaining actions to prevent silent resolve "
                    "(conversation=%d)",
                    ctx.conversation_id,
                )
                break

    # Derive outcome from actual results, not just action types.
    # If escalate action existed but was blocked, outcome is 'responded' not 'escalated'.
    has_escalate_action = any(a.get("type") == "escalate" for a in actions)
    if has_escalate_action and not escalation_succeeded:
        outcome = "responded"
        logger.warning(
            "[ActionExecutor] Escalation was blocked -- outcome set to "
            "'responded', not 'escalated' (conversation=%d)",
            ctx.conversation_id,
        )
    else:
        outcome = _derive_outcome(actions)

    logger.info(
        "[ActionExecutor] All actions executed (conversation=%d, "
        "outcome=%s, count=%d)",
        ctx.conversation_id,
        outcome,
        len(actions),
    )
