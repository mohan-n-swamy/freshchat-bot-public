"""Operating constants carried forward from freshchat-bot config/constants.ts.

Every value here is ported faithfully from the production TypeScript bot.
Do NOT "improve" thresholds without validating against live traffic patterns.
"""

# ---------------------------------------------------------------------------
# Operating hours (IST)
# ---------------------------------------------------------------------------
OPERATING_HOURS_START = "06:05"
OPERATING_HOURS_END = "22:55"

# ---------------------------------------------------------------------------
# Pipeline thresholds
# ---------------------------------------------------------------------------
MAX_BOT_MESSAGES_BEFORE_ESCALATION = 6
MAX_CLARIFYING_QUESTIONS = 2
MAX_DETAIL_FETCH = 10  # max CRM request-detail fetches (parallel)

# ---------------------------------------------------------------------------
# Timing / TTLs
# ---------------------------------------------------------------------------
REOPEN_WINDOW_MINUTES = 60
# Escalation dedup TTL -- short to cover pipeline + straggler webhooks.
# Previously 7 days in TS -- silenced returning customers for a week.
ESCALATED_TTL_SECONDS = 30
MESSAGE_DEDUP_TTL = 3600
CONV_LOCK_TTL = 20
HANDOFF_TTL_SECONDS = 48 * 60 * 60  # 48 hours -- agent metrics cron
CLASSIFICATION_TTL_SECONDS = 90 * 24 * 60 * 60  # 90 days
AGENT_METRICS_TTL_SECONDS = 90 * 24 * 60 * 60

# ---------------------------------------------------------------------------
# Agent capacity
# ---------------------------------------------------------------------------
MAX_AGENT_ACTIVE_CHATS = 3

# ---------------------------------------------------------------------------
# HMAC
# ---------------------------------------------------------------------------
HMAC_TIMESTAMP_TOLERANCE_SECONDS = 300

# ---------------------------------------------------------------------------
# URLs and templates
# ---------------------------------------------------------------------------
OMS_LINK_TEMPLATE = "https://oms.ops.example.org/request/{order_id}"
CRM_PORTAL_LINK_TEMPLATE = "https://crm.ops.example.org/request/{order_id}"

# ---------------------------------------------------------------------------
# catalog cities (test catalog search)
# ---------------------------------------------------------------------------
CATALOG_REGIONS = ("BLR", "HYD", "MUM", "NOA", "DEL")

# ---------------------------------------------------------------------------
# CRM request_status -> human-readable status name.
# Keys are lowercase raw values from CRM. Any unknown value falls through
# to 'Unknown' (not 'Requested' as the old silent fallback -- a new order and
# a payment-blocked ready report are very different states and must not be
# conflated).
# ---------------------------------------------------------------------------
STATUS_MAP: dict[str, str] = {
    # Pre-collection
    "requested": "Requested",
    "scheduled": "Scheduled",
    "confirmed": "Scheduled",
    # Collection in progress
    "collection_assigned": "Collection Assigned",
    "enroute": "Collection Assigned",
    "specialist_on_the_way": "Collection Assigned",
    # Collection done
    "collected": "Collected",
    "collection_in_process": "Collected",
    "collection_completed": "Collected",
    "delivering_sample_to_lab": "Collected",
    # Lab processing
    "sample_received_in_lab": "Processing",
    "processing": "Processing",
    "in_process": "Processing",
    "partial_reports_ready": "Processing",
    # Reports ready -- split by payment state because behavior diverges entirely
    "reports_ready": "Reports Ready",
    "reports_partially_ready": "Reports Ready",
    "reports_ready_payment_not_completed": "Reports Ready - Unpaid",
    "reports_partially_ready_payment_not_completed": "Reports Ready - Unpaid",
    # Terminal
    "completed": "Completed",
    "cancelled": "Cancelled",
    "rnr": "RNR",
}

# ---------------------------------------------------------------------------
# Priority for active-order selection when a customer has multiple orders.
# Higher = "this is the one the customer is most likely asking about right now".
#
# Ranking rationale (from freshchat-bot):
#   7 -- Reports ready but blocked on payment: customer is stuck and frustrated
#   6 -- Collection Assigned: FieldSpecialist in motion, timing-sensitive
#   5 -- Scheduled: upcoming, reschedule window
#   4 -- Reports Ready (paid, deliverable): customer likely asking for link
#   3 -- Requested: new booking, not yet actioned
#   2 -- Processing: in lab, wait state
#   1 -- Collected: sample collected, awaiting lab
#   0 -- Completed / Cancelled / RNR / Unknown: not active
# ---------------------------------------------------------------------------
ORDER_PRIORITY: dict[str, int] = {
    "Reports Ready - Unpaid": 7,
    "Collection Assigned": 6,
    "Scheduled": 5,
    "Reports Ready": 4,
    "Requested": 3,
    "Processing": 2,
    "Collected": 1,
    "Completed": 0,
    "RNR": 0,
    "Cancelled": 0,
    "Unknown": 0,
}

# ---------------------------------------------------------------------------
# Noise filter patterns (ported from freshchat-bot constants.ts)
# ---------------------------------------------------------------------------

# CSAT patterns -- matched as EXACT strings (case-insensitive), NOT substrings.
# "ok" was removed in TS -- it substring-matched "book", "look", etc. and
# silently killed real messages.
CSAT_PATTERNS = ["it was good", "i am unhappy", "it was okay", "rating", "resolved"]

# Bot echo detection string
BOT_ECHO = "Hi, I am Riya"

# Stray ACK patterns -- exact match after recent resolution
STRAY_ACK_PATTERNS = ["ok thanks", "got it", "thank you", "okay", "thanks"]

# ---------------------------------------------------------------------------
# Intent taxonomy (canonical list)
# ---------------------------------------------------------------------------
INTENTS = [
    "report_query", "specialist_tracking", "reschedule", "order_status",
    "payment_query", "fasting_query", "invoice_query", "vip_membership",
    "test_pricing", "new_booking", "package_suggestion", "serviceability",
    "catch_all", "refund_query", "sample_issue", "complaint",
    "report_disbelief", "nearest_occ", "cancel", "non_customer",
]

# ---------------------------------------------------------------------------
# Reporting / routing
# ---------------------------------------------------------------------------
INSIDE_SALES_INTENTS = {
    "test_pricing",
    "new_booking",
    "package_suggestion",
    "serviceability",
    "vip_membership",
}
JUNK_INTENTS = {"non_customer"}

# ---------------------------------------------------------------------------
# App nudge template (ported from freshchat-bot constants.ts)
# ---------------------------------------------------------------------------
def app_nudge(name: str | None = None) -> str:
    """Build the app download nudge message, optionally personalized."""
    greeting = (
        f"Thank you for reaching out, {name}! \U0001f64f"
        if name
        else "Thank you for reaching out! \U0001f64f"
    )
    return (
        f"{greeting}\n"
        "Get the NorthstarOps app for the fastest 24\u00d77 self-service:\n"
        "\u2022 Track your sample collection live\n"
        "\u2022 Access reports instantly\n"
        "\u2022 Book or reschedule in seconds\n"
        "\u2022 Pay seamlessly anytime\n"
        "\U0001f4f1 Download now: https://app.example.org/download"
    )

# ---------------------------------------------------------------------------
# Token pricing (cost tracking)
# ---------------------------------------------------------------------------
HUMAN_COST_PER_INTERACTION_INR = 36

TOKEN_PRICING: dict[str, dict[str, float]] = {
    "claude": {"input_per_1m": 0.25, "output_per_1m": 1.25},
    "openai": {"input_per_1m": 0.15, "output_per_1m": 0.60},
    "google": {"input_per_1m": 0.10, "output_per_1m": 0.40},
}
