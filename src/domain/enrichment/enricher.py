"""Enrichment orchestrator -- CRM lookup, order selection, OMS detail.

Runs after normalization. Populates PipelineContext with customer data,
order list, and active order details from NorthstarOps internal APIs.
"""

from __future__ import annotations

import logging
from typing import Any

from src.config.settings import get_settings
from src.domain.enrichment.crm_client import CRMClient
from src.domain.enrichment.oms_client import OMSClient
from src.models.pipeline_context import PipelineContext
from src.utils.phone import mask_phone

logger = logging.getLogger(__name__)

# Order statuses that count as "active" (most recent wins)
ACTIVE_STATUSES: set[str] = {
    "confirmed",
    "scheduled",
    "assigned",
    "in_progress",
    "sample_collected",
    "processing",
    "partially_completed",
}


def _select_active_order(orders: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Select the most recent active (non-cancelled, non-completed) order.

    Heuristic: orders are assumed sorted by creation date desc from the API.
    Pick the first one whose status is in ACTIVE_STATUSES.
    Fall back to the most recent order regardless of status.
    """
    if not orders:
        return None

    for order in orders:
        status = order.get("status", "").lower()
        if status in ACTIVE_STATUSES:
            return order

    # Fallback: most recent order (first in list)
    return orders[0]


async def enrich(ctx: PipelineContext) -> None:
    """Enrich pipeline context with CRM and OMS data.

    Steps:
      1. CRM lookup by phone -> customer record
      2. Get order list for customer
      3. Select active order (most recent non-terminal)
      4. OMS detail fetch for active order
      5. Store all on PipelineContext

    Args:
        ctx: Pipeline context (modified in-place).
    """
    settings = get_settings()

    crm = CRMClient(settings.crm_api_base, settings.crm_api_key)
    oms = OMSClient(settings.oms_api_base, settings.crm_api_key)

    try:
        # 1. CRM lookup
        if not ctx.phone_10:
            logger.warning(
                "Enrichment skipped: no phone_10 (conversation=%d)",
                ctx.conversation_id,
            )
            return

        customer = await crm.lookup_by_phone(ctx.phone_10)
        if not customer:
            logger.info(
                "No CRM record for phone=%s (conversation=%d)",
                mask_phone(ctx.phone_10),
                ctx.conversation_id,
            )
            return

        ctx.crm_contact = customer
        customer_id = customer.get("id") or customer.get("customer_id")

        if not customer_id:
            logger.warning(
                "CRM record has no ID for phone=%s", mask_phone(ctx.phone_10)
            )
            return

        # 2. Get order list
        orders = await crm.get_orders(customer_id)
        ctx.orders = orders

        # 3. Select active order
        active = _select_active_order(orders)

        if active:
            active_order_id = (
                active.get("order_id")
                or active.get("id")
                or ctx.order_id
            )

            # If customer mentioned a specific order ID, prefer that
            if ctx.order_id:
                specific = next(
                    (
                        o
                        for o in orders
                        if o.get("order_id") == ctx.order_id
                        or str(o.get("id")) == ctx.order_id
                    ),
                    None,
                )
                if specific:
                    active = specific
                    active_order_id = ctx.order_id

            # 4. OMS detail fetch
            if active_order_id:
                detail = await oms.get_order(str(active_order_id))
                if detail:
                    active = {**active, **detail}

                    # Extract order owner phone for auth gate
                    owner_phone = detail.get("customer_phone") or detail.get(
                        "phone"
                    )
                    if owner_phone:
                        ctx.order_owner_phone = owner_phone

            ctx.active_order = active

        logger.info(
            "Enrichment complete: conversation=%d, orders=%d, active=%s",
            ctx.conversation_id,
            len(orders),
            active.get("order_id", "none") if active else "none",
        )

    finally:
        await crm.close()
        await oms.close()
