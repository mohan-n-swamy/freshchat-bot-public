"""PARTNER_ORDER guard -- detect partner-settled orders and resolve redirect contact.

Ported faithfully from freshchat-bot src/pipeline/guards.ts evaluatePartnerOrder().

Logic:
  - No partner name -> treat as D2C (no blocking)
  - Partner name exists but patient paid -> treat as D2C (ServiceHub/B2C clinic order)
  - Partner-settled (partner paid) -> block report/invoice, redirect to partner

The TS bot also looks up partner contacts from a JSON file for redirect info.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

logger = logging.getLogger(__name__)

# Configurable B2B partner contacts for redirect messages (override via PARTNER_CONTACTS_JSON).
_DEFAULT_PARTNER_CONTACTS: dict[str, dict[str, str]] = {
    "acme_corp": {"name": "Acme Corp", "contact": "Acme Corp benefits portal or support"},
    "globex_benefits": {"name": "Globex Benefits", "contact": "Globex Benefits app or support"},
    "initech_health": {"name": "Initech Health", "contact": "Initech Health support team"},
}
PARTNER_CONTACTS: dict[str, dict[str, str]] = (
    json.loads(os.environ["PARTNER_CONTACTS_JSON"])
    if os.environ.get("PARTNER_CONTACTS_JSON")
    else dict(_DEFAULT_PARTNER_CONTACTS)
)


def check_partner_order(
    active_order: dict[str, Any] | None,
) -> tuple[bool, list[str], str]:
    """Check if the order is partner-settled and should block report/invoice.

    Args:
        active_order: Active order dict (may be None).

    Returns:
        Tuple of:
          - is_blocked: whether any intents are blocked
          - blocked_intents: list of intent names that are blocked
          - reason: human-readable explanation (empty string if not blocked)
    """
    if not active_order:
        # No partner -- treat as D2C
        return (False, [], "")

    partner_name = (
        active_order.get("partner_name")
        or active_order.get("partnerName")
        or ""
    )

    if not partner_name:
        # No partner -- treat as D2C
        return (False, [], "")

    paid_by_patient = active_order.get("paid_by_patient", True)
    if isinstance(paid_by_patient, str):
        paid_by_patient = paid_by_patient.lower() in ("true", "1", "yes")

    if paid_by_patient:
        # Partner name exists but patient paid -- treat as D2C (ServiceHub/B2C clinic order)
        return (False, [], "")

    # Partner-settled order: block report and invoice access
    logger.info(
        "PARTNER_ORDER: partner-settled order detected (partner=%s, order=%s)",
        partner_name,
        active_order.get("request_id") or active_order.get("order_id", "unknown"),
    )

    return (True, ["report_query", "invoice_query"], "partner_settled")
