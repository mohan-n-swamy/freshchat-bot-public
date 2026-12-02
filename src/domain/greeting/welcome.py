"""Welcome message for conversation_created events.

Sends a greeting via the Chatwoot API when a new conversation starts.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.chatwoot_client.client import ChatwootClient

logger = logging.getLogger(__name__)

WELCOME_TEMPLATE = (
    "Hi{name_part}! I'm the NorthstarOps assistant. "
    "How can I help you today?\n\n"
    "I can help with:\n"
    "- Report status and delivery\n"
    "- Order tracking\n"
    "- Payment queries\n"
    "- Test pricing and packages\n"
    "- Nearest collection centre\n"
    "- And more!\n\n"
    "Just type your question and I'll do my best to assist."
)


def _build_welcome_message(sender_name: str = "") -> str:
    """Build the welcome message with optional name personalization.

    Args:
        sender_name: Customer's display name (may be empty).

    Returns:
        Formatted welcome message string.
    """
    name_part = f" {sender_name}" if sender_name else ""
    return WELCOME_TEMPLATE.format(name_part=name_part)


async def send_welcome(
    client: ChatwootClient,
    conversation_id: int,
    sender_name: str = "",
) -> None:
    """Send welcome message for a new conversation.

    Args:
        client: ChatwootClient instance.
        conversation_id: Chatwoot conversation ID.
        sender_name: Customer's display name.
    """
    message = _build_welcome_message(sender_name)

    try:
        await client.send_message(conversation_id, message)
        logger.info(
            "Welcome message sent (conversation=%d)", conversation_id
        )
    except Exception:
        logger.exception(
            "Failed to send welcome message (conversation=%d)",
            conversation_id,
        )
