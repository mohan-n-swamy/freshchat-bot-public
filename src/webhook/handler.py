"""Webhook event routing.

Routes by event type:
- conversation_created -> greeting
- message_created (incoming only) -> pipeline
- all others -> acknowledge and drop

Guards:
- If assignee is non-null and not the bot -> drop (NEVER_INTERRUPT_HUMAN)
- If status is "open" -> drop (human took over)
"""

from __future__ import annotations

from typing import Any

from src.utils.logger import get_logger

logger = get_logger(__name__)


def _is_incoming_message(payload: dict[str, Any]) -> bool:
    """Check if the message is incoming (from customer).

    message_type can be string "incoming" or int 0.
    """
    msg_type = payload.get("message_type")
    return msg_type in ("incoming", 0)


def _should_bot_handle(payload: dict[str, Any], bot_id: int | None = None) -> bool:
    """Check NEVER_INTERRUPT_HUMAN and status guards.

    Returns True if bot should proceed. False if it should drop silently.
    """
    conversation = payload.get("conversation", {})
    meta = conversation.get("meta", {})
    assignee = meta.get("assignee")
    status = conversation.get("status", "pending")

    # If conversation is open, a human agent took over
    if status == "open":
        logger.info(
            "Dropping: conversation %s status is 'open' (human took over)",
            conversation.get("id"),
        )
        return False

    # If assignee exists and is not the bot, don't interrupt
    if assignee is not None:
        assignee_id = assignee.get("id") if isinstance(assignee, dict) else None
        if bot_id is not None and assignee_id == bot_id:
            # Assignee IS the bot -- proceed
            return True
        if assignee_id is not None:
            logger.info(
                "Dropping: conversation %s assigned to agent %s (NEVER_INTERRUPT_HUMAN)",
                conversation.get("id"),
                assignee_id,
            )
            return False

    return True


async def route_webhook(
    payload: dict[str, Any],
    pipeline_fn: Any = None,
    greeting_fn: Any = None,
    bot_id: int | None = None,
) -> dict[str, str]:
    """Route a webhook payload to the appropriate handler.

    Args:
        payload: Parsed webhook JSON.
        pipeline_fn: Async callable for message processing pipeline.
        greeting_fn: Async callable for conversation_created greeting.
        bot_id: The bot's agent ID in Chatwoot (for assignee check).

    Returns:
        Status dict indicating what action was taken.
    """
    event = payload.get("event", "")

    if event == "conversation_created":
        logger.info("Event: conversation_created, conversation_id=%s", payload.get("id"))
        if greeting_fn is not None:
            await greeting_fn(payload)
        return {"status": "greeting_sent"}

    if event == "message_created":
        if not _is_incoming_message(payload):
            logger.info("Dropping: message_type is not incoming")
            return {"status": "ignored_non_incoming"}

        if payload.get("private", False):
            logger.info("Dropping: private message")
            return {"status": "ignored_private"}

        if not _should_bot_handle(payload, bot_id):
            return {"status": "dropped_guard"}

        logger.info(
            "Processing message_created: conversation_id=%s, message_id=%s",
            payload.get("conversation", {}).get("id"),
            payload.get("id"),
        )
        if pipeline_fn is not None:
            await pipeline_fn(payload)
        return {"status": "pipeline_started"}

    # All other events: acknowledge and drop
    logger.info("Event: %s -- acknowledged, no action", event)
    return {"status": "acknowledged"}
