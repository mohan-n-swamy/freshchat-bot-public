"""Intent taxonomy -- all 20 intents from freshchat-bot.

Ported faithfully from freshchat-bot src/config/constants.ts INTENTS.
"""

from enum import StrEnum


class Intent(StrEnum):
    """Customer intent classification.

    Carried forward from freshchat-bot. Each intent maps to a handler
    that determines bot behavior (respond, escalate, offer self-service).
    """

    REPORT_QUERY = "report_query"
    SPECIALIST_TRACKING = "specialist_tracking"
    RESCHEDULE = "reschedule"
    ORDER_STATUS = "order_status"
    PAYMENT_QUERY = "payment_query"
    FASTING_QUERY = "fasting_query"
    INVOICE_QUERY = "invoice_query"
    VIP_MEMBERSHIP = "vip_membership"
    TEST_PRICING = "test_pricing"
    NEW_BOOKING = "new_booking"
    PACKAGE_SUGGESTION = "package_suggestion"
    SERVICEABILITY = "serviceability"
    CATCH_ALL = "catch_all"
    REFUND_QUERY = "refund_query"
    SAMPLE_ISSUE = "sample_issue"
    COMPLAINT = "complaint"
    REPORT_DISBELIEF = "report_disbelief"
    NEAREST_OCC = "nearest_occ"
    CANCEL = "cancel"
    NON_CUSTOMER = "non_customer"


# Intents that require an active order to be useful
ORDER_DEPENDENT_INTENTS: set[Intent] = {
    Intent.REPORT_QUERY,
    Intent.SPECIALIST_TRACKING,
    Intent.RESCHEDULE,
    Intent.ORDER_STATUS,
    Intent.PAYMENT_QUERY,
    Intent.INVOICE_QUERY,
    Intent.REFUND_QUERY,
    Intent.SAMPLE_ISSUE,
    Intent.REPORT_DISBELIEF,
    Intent.CANCEL,
}

# Intents that always route to Inside Sales (from TS INSIDE_SALES_INTENTS)
INSIDE_SALES_INTENTS: set[Intent] = {
    Intent.TEST_PRICING,
    Intent.NEW_BOOKING,
    Intent.PACKAGE_SUGGESTION,
    Intent.SERVICEABILITY,
    Intent.VIP_MEMBERSHIP,
}

# Intents classified as junk (from TS JUNK_INTENTS)
JUNK_INTENTS: set[Intent] = {
    Intent.NON_CUSTOMER,
}

# NOTE: The TS bot does NOT have an "ESCALATION_ONLY_INTENTS" concept.
# Reschedule/cancel are handled via self-service links when available,
# and only escalated when links are unavailable or canReschedule/canCancel is false.
# The LLM decides escalation based on the system prompt instructions.
# This set is kept minimal -- only intents that ALWAYS need a human regardless.
ESCALATION_ONLY_INTENTS: set[Intent] = {
    Intent.COMPLAINT,
    Intent.REPORT_DISBELIEF,
}
