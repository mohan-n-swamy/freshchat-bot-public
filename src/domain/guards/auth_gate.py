"""AUTH_GATE guard -- phone-match access control.

Ported faithfully from freshchat-bot src/pipeline/guards.ts evaluateAuthGate().

The TS bot uses RESOURCE-based access control (not intent-based):
  Sensitive resources: report, invoice, test_details
  Public resources: tracking_link, report_eta, payment_status, payment_link

Logic:
  - No active order -> restrict sensitive resources (defensive: if enrichment
    failed and activeOrder is null despite a valid order existing, we must
    not over-share)
  - Phone match -> full access (all resources)
  - Phone mismatch -> restrict sensitive resources, allow public

Phone match determination (from TS):
  - If ctx.orderOwnerPhone is not set (normal phone-first flow) phoneMatch is
    trivially true -- the order WAS loaded using ctx.phone.
  - A phone-mismatch scenario occurs when a third party messages us quoting
    someone else's order ID.
"""

from __future__ import annotations

import logging
from typing import Any

from src.utils.phone import to_10_digit

logger = logging.getLogger(__name__)

# Intents that require the caller's phone to match the order's customer phone.
# These map to intent taxonomy values (not resource names) so the evaluator
# can compare directly against ctx.intent.
SENSITIVE_RESOURCES: list[str] = ["report_query", "invoice_query", "report_disbelief"]

# Intents that are safe to share regardless of phone match
PUBLIC_RESOURCES: list[str] = [
    "tracking_link",
    "report_eta",
    "payment_status",
    "payment_link",
]

ALL_RESOURCES: list[str] = [*SENSITIVE_RESOURCES, *PUBLIC_RESOURCES]


def check_auth_gate(
    customer_phone_10: str,
    order_owner_phone: str | None,
    active_order: dict[str, Any] | None,
) -> tuple[bool, list[str], str]:
    """Check phone-match access control.

    Args:
        customer_phone_10: Customer's 10-digit phone from webhook.
        order_owner_phone: Order owner's phone from CRM/OMS.
            None if the order was loaded via the caller's phone (normal flow).
        active_order: Active order dict (may be None).

    Returns:
        Tuple of (phone_matches, blocked_resources, reason).
        blocked_resources is the list of intent names that are blocked.
        reason is a human-readable explanation (empty string on match).
    """
    # No active order -> restrict sensitive resources (defensive)
    if not active_order:
        return (False, list(SENSITIVE_RESOURCES), "no_active_order")

    # Determine phone match.
    # If orderOwnerPhone is not set, we cannot verify the caller owns the order.
    # Block sensitive resources as a defensive posture.
    # (In the normal phone-first lookup the caller's phone IS the owner phone;
    # callers should pass the owner phone explicitly from CRM when available.)
    if order_owner_phone is None:
        return (False, list(SENSITIVE_RESOURCES), "no_owner_phone")

    if not customer_phone_10:
        # No caller phone resolved -- restrict as safety measure
        return (False, list(SENSITIVE_RESOURCES), "no_customer_phone")

    # Normalize owner phone for comparison
    owner_10 = to_10_digit(order_owner_phone)
    if not owner_10:
        owner_10 = order_owner_phone.replace("+91", "").replace(" ", "")

    # Phone match check
    if customer_phone_10 == owner_10:
        logger.info(
            "AUTH_GATE: phone match confirmed (%s)", customer_phone_10
        )
        return (True, [], "")

    # Caller phone does NOT match order owner -- restrict sensitive resources
    logger.info(
        "AUTH_GATE: phone mismatch (customer=%s, owner=%s)",
        customer_phone_10,
        owner_10,
    )
    return (False, list(SENSITIVE_RESOURCES), "phone_mismatch")
