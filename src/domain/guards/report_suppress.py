"""REPORT_SUPPRESSION guard -- suppress reports if unpaid or partner-blocked.

Ported faithfully from freshchat-bot src/pipeline/guards.ts evaluateReportSuppression().

Rules:
  1. Payment must be complete before sharing reports.
     paymentStatus != 'paid' -> suppress.
  2. Partner-blocked reports: if the order has a partner name AND report
     communication is disabled -> block.
     EXCEPTION: ServiceHub/D2C orders (isD2cOrder === true) are NEVER partner-blocked.
     Check partnerName directly (not just is_partner_blocked) because
     paid_by_patient=true orders still have partner report controls.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


def check_report_suppression(
    active_order: dict[str, Any] | None,
    is_partner_blocked: bool,
) -> tuple[bool, str]:
    """Check if report delivery should be suppressed.

    Args:
        active_order: Active order dict (may be None).
        is_partner_blocked: Whether PARTNER_ORDER guard blocked this order.

    Returns:
        Tuple of (should_suppress, reason).
    """
    if not active_order:
        return (False, "")

    # Rule 1: payment must be complete before sharing reports
    payment_status = (
        active_order.get("payment_status", "")
        or active_order.get("paymentStatus", "")
        or ""
    ).lower().strip()

    if payment_status != "paid" and payment_status != "":
        logger.info(
            "REPORT_SUPPRESSION: unpaid order (status=%s, order=%s)",
            payment_status,
            active_order.get("request_id")
            or active_order.get("order_id", "unknown"),
        )
        return (True, "unpaid")

    # Rule 2: partner-blocked reports.
    # If the caller explicitly passed is_partner_blocked=True (from PARTNER_ORDER
    # guard result), respect it directly.
    # Also check partnerName + flags directly for defence-in-depth.
    # EXCEPTION: ServiceHub/D2C orders (isD2cOrder === true) are NEVER partner-blocked.
    if is_partner_blocked:
        return (True, "partner_blocked")

    partner_name = (
        active_order.get("partner_name")
        or active_order.get("partnerName")
        or ""
    )
    is_d2c = active_order.get("is_d2c_order", True) or active_order.get(
        "isD2cOrder", True
    )
    is_partner_report_enabled = active_order.get(
        "is_partner_report_enabled", False
    ) or active_order.get("isPartnerReportEnabled", False)

    if partner_name and not is_d2c and not is_partner_report_enabled:
        return (True, "partner_blocked")

    return (False, "")
