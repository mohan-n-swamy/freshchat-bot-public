"""Phone and order ID normalization layer.

Extracts and normalizes phone numbers and order IDs from webhook payloads
and message content. Runs early in the pipeline before enrichment.
"""

from __future__ import annotations

import logging

from src.models.pipeline_context import PipelineContext
from src.utils.order_id import extract_order_id
from src.utils.phone import to_10_digit, to_e164

logger = logging.getLogger(__name__)


async def normalize(ctx: PipelineContext) -> None:
    """Normalize phone and extract order ID from message content.

    Updates ctx in-place:
      - ctx.phone: E.164 format (for Chatwoot API calls)
      - ctx.phone_10: 10-digit (for CRM lookups)
      - ctx.order_id: extracted from message text (if present)
    """
    # Phone normalization
    if ctx.phone:
        e164 = to_e164(ctx.phone)
        if e164:
            ctx.phone = e164
            ctx.phone_10 = to_10_digit(e164)
        else:
            logger.warning(
                "Could not normalize phone: %s (conversation=%d)",
                ctx.phone,
                ctx.conversation_id,
            )

    # Order ID extraction from message content
    if ctx.message_content:
        order_id = extract_order_id(ctx.message_content)
        if order_id:
            ctx.order_id = order_id
            logger.info(
                "Extracted order_id=%s from message (conversation=%d)",
                order_id,
                ctx.conversation_id,
            )
