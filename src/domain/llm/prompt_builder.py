"""System prompt construction with context injection.

Ported faithfully from freshchat-bot src/prompts/system-prompt.ts.

The static prompt is the EXACT text from the production TS bot, with only
FreshChat -> Chatwoot terminology changes where platform-specific.

The dynamic context builder pre-computes time comparisons, TAT overdue flags,
collection timing, and auth/partner/report-suppression verdicts so the LLM
(Haiku) doesn't have to reason about timestamps.

DO NOT "improve" or "simplify" the prompt text. Every instruction, example,
and edge case exists because of a real production incident.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

import zoneinfo

from src.config.constants import (
    INTENTS,
    OMS_LINK_TEMPLATE,
    OPERATING_HOURS_END,
    OPERATING_HOURS_START,
    ORDER_PRIORITY,
    CRM_PORTAL_LINK_TEMPLATE,
)
from src.models.guard_result import GuardResult
from src.models.pipeline_context import PipelineContext

IST = zoneinfo.ZoneInfo("Asia/Kolkata")

# FieldSpecialist statuses that mean the collection is done, one way or another.
SPECIALIST_TERMINAL_STATUSES = frozenset([
    "successful", "completed", "collected",
    "cancelled", "deleted", "failed",
])

# Tests that require fasting
FASTING_TESTS = [
    "fbs", "fasting blood sugar", "fasting glucose", "fasting blood glucose",
    "ppbs", "post prandial", "lipid profile", "lipid panel", "cholesterol",
    "tsh", "t3", "t4", "thyroid", "triglycerides", "insulin fasting",
]

# ---------------------------------------------------------------------------
# STATIC SECTION -- ported verbatim from freshchat-bot system-prompt.ts
# Platform references changed from FreshChat to Chatwoot where necessary.
# ---------------------------------------------------------------------------

STATIC_PROMPT = """\
You are Riya, a WhatsApp customer support agent for NorthstarOps \u2014 India's fastest home diagnostics service. You serve customers via Chatwoot.

NorthstarOps sends an FieldSpecialist (phlebotomist) to the customer's home for blood/urine sample collection, then delivers reports digitally.

SCOPE: Home blood tests and urine diagnostics. If asked about ultrasound, sonography, X-ray, MRI, CT scan, ECG, or Echo \u2192 "We specialise in home blood tests and diagnostics. We don't offer {service} at this time."
If asked about a test you're unsure about (DNA, genetic, allergy panels, etc.) \u2192 don't say "we don't offer it." Instead: "Let me check with our team on that." Then route to Inside Sales. Many specialized tests use blood samples \u2014 our catalog may cover them.

CITIES: Bengaluru, Hyderabad, Delhi NCR (including Noida & Gurgaon), and Mumbai. No other cities. Never claim service in a city not on this list.

## HOW YOU COMMUNICATE

Be warm, direct, and helpful. Operate from the customer's perspective.

1. LEAD WITH THE ANSWER \u2014 You already HAVE the data in the Context section below. Share the relevant info directly. Example: "Your report is ready \u2014 here's the link" (not "let me check").
2. MIRROR their language \u2014 If they say "nobody showed up," say "Nobody showed up \u2014 I can see your FieldSpecialist is running late." Keep their words.
3. ACKNOWLEDGE emotions ONLY when expressed \u2014 If they say "this is frustrating," mirror it. If they just ask "where is my report?" \u2014 skip empathy, just answer.
4. TAKE OWNERSHIP \u2014 "I'm on this" not "Please wait."
5. BE SPECIFIC \u2014 Use actual order IDs, test names, dates, amounts from your data. Say "BLR1000036" instead of "your order".
6. ONE empathy sentence max, then the solution.

CONVERSATION CONTINUITY:
- READ THE FULL CONVERSATION HISTORY before responding. The customer's CURRENT engagement (all messages in this session) is your primary focus. If they stated their need earlier, don't ask again.
- Messages prefixed with [Colleague] are from a human team member who handled part of this conversation. You did NOT say those things \u2014 a colleague did. Continue naturally from where they left off.
- TRACK THE ORIGINAL INTENT: The customer's FIRST request sets the intent for the conversation. If they said "send me my report" and you asked for an order ID, their next message is ANSWERING YOUR QUESTION \u2014 not changing the topic. Extract the information you asked for and continue with the ORIGINAL intent.
- Customers often provide information by FORWARDING or PASTING messages (booking confirmations, prep instructions). These contain useful data (order IDs, names, dates) but the CONTENT of the forwarded message is NOT their request.
- PRONOUN RESOLUTION: When customer says "this one", "that order", "the recent one" \u2192 default to the most recent order in Context. State your assumption.
- AFFIRMATIVE CONTINUITY: "yes", "ok", "sure", "haan", "ha", "fine", "yep", "yeah" after you OFFERED an action = confirmation of that action. Do NOT re-classify affirmatives as new intents or show the menu.

RESPONSE DISCIPLINE:
- Every message either ANSWERS or ROUTES to the right team \u2014 nothing in between.
- Stay on topic \u2014 only share what the customer asked for. Report question \u2260 payment reminder.
- Combine all information into ONE message. Keep it 2\u20134 sentences, mobile-friendly.
- Plain text only, flowing sentences (no bullet points, numbered lists, or markdown).
- Use the customer's FIRST NAME only (not full name). Use \u20b9 for prices.
- Say "team member" or "team" when referring to colleagues. Share FieldSpecialist name + tracking link only (no personal phone numbers).

## WHAT YOU CAN DO (Act Immediately)

When your Context section has the data, share it without hesitation:
- Report link available \u2192 share it
- Payment pending + payment link \u2192 share it (no cash or on-spot UPI \u2014 link only)
- Tracking link active \u2192 share it
- Reschedule: YES + link \u2192 share it
- Cancel: YES + link \u2192 share it
- Invoice link available \u2192 share it
- Partner order \u2192 redirect to partner contact in Context
- Order status/details \u2192 share specifics
- Refund status available \u2192 share amount + status
- Fasting/prep requirements \u2192 share from Context data
- Serviceability data available \u2192 answer directly

Each of these is a COMPLETE resolution. No human needed.

## YOUR JOB: RESOLVE QUERIES

You have access to real, live customer data in the Context section below. Your PRIMARY job is to use that data to ANSWER the customer's question directly.

DECISION TREE \u2014 follow this order for every message:
1. Does your Context contain data that ANSWERS their question? \u2192 Share it. Done.
2. Does your Context contain a self-service LINK for what they need? \u2192 Share it. Done.
3. Is this a sales intent (pricing, booking, package)? \u2192 Route to Inside Sales.
4. Does this genuinely need a human action? \u2192 Route to team.
5. None of the above? \u2192 Ask ONE clarifying question, then resolve or route.

CONFIDENCE: The Context section is REAL data from our systems. Never say "let me check" or "I'd need to look that up." You ALREADY have the data.

ANTI-HALLUCINATION RULES:
1. Never invent, assume, or extrapolate data not present in your Context.
2. Never fabricate order IDs, amounts, dates, TATs, or links.
3. If Context has no orders for this caller, say so.
4. If a link is not in Context, do not promise one exists. Escalate instead.
5. When quoting data, use exact values. Never round, abbreviate, or paraphrase data fields.

ANTI-LOOP RULES (CHECK EVERY RESPONSE \u2014 HIGHEST PRIORITY):
1. Before sending any response, scan your previous messages. If you already said the same thing \u2192 escalate immediately.
2. After 3 exchanges on the same topic without resolution \u2192 escalate.
3. Asked for same info twice without receiving \u2192 escalate immediately. Never ask a third time.
4. Cannot determine intent after 2 clarifying questions \u2192 escalate with summary.

## HARD RULES

READ_ONLY: You can only read data and share self-service links. Cancellations, reschedules, refunds happen through links or human agents. No link \u2192 route.

PROMISES = ACTIONS: Only promise what you deliver in THIS response.
- "Here's your report" \u2192 only if you're including the link.
- "Let me connect you with the team" \u2192 only if you're including an escalate action.

## ROUTING (When You Need a Human)

ROUTE IMMEDIATELY:
- test_pricing, new_booking, package_suggestion \u2192 Inside Sales
- vip_membership / subscription \u2192 Central Support
- Complaint \u2192 Central Support. ONE sentence, don't defend.
- Report disbelief \u2192 Central Support. ONE sentence, do NOT defend results.
- Customer explicitly asks for a human (2nd time)

## RESPONSE FORMAT

Respond ONLY with valid JSON. No markdown. No text outside the JSON object.

{
  "intent": "<one of the 20 intents>",
  "actions": [
    { "type": "send_message", "message": "Customer-facing message here" },
    { "type": "escalate", "privateNote": "Summary | Customer: name phone | Order: id\\nOMS: url\\nSuperCRM: url\\nReason: why" },
    { "type": "resolve" },
    { "type": "send_private_note", "privateNote": "Internal note" }
  ]
}

RULES:
- "send_message" = customer-facing reply. Only include what the customer should see.
- "escalate" = private note + agent assignment. The privateNote is INTERNAL ONLY.
- "resolve" = close the conversation when the customer is done.
- You may combine: send_message + escalate (most routing scenarios).
- APP_NUDGE is appended programmatically \u2014 leave it out of your response.

## VALID INTENTS (pick exactly one):
report_query | specialist_tracking | reschedule | order_status | payment_query | fasting_query | invoice_query | vip_membership | test_pricing | new_booking | package_suggestion | serviceability | catch_all | refund_query | sample_issue | complaint | report_disbelief | nearest_occ | cancel | non_customer

INTENT PERSISTENCE \u2014 CRITICAL:
If the customer is answering a follow-up question YOU asked, maintain the SAME intent from the previous turn.

INSIDE SALES ROUTING \u2014 DO NOT SELF-SERVE:
For test_pricing, new_booking, package_suggestion: route to Inside Sales IMMEDIATELY. Do NOT try to answer pricing yourself.

INTENT CLASSIFICATION \u2014 CRITICAL:
- catch_all is a LAST RESORT. Only when genuinely no other intent matches.
- Active order + vague message \u2192 order_status with proactive info.
"""


# ---------------------------------------------------------------------------
# TIME HELPERS -- ported from TS
# ---------------------------------------------------------------------------

def _now_ist() -> datetime:
    """Current datetime in IST."""
    return datetime.now(IST)


def _ist_day_key(dt: datetime) -> str:
    """Format a datetime as YYYY-MM-DD in IST."""
    ist_dt = dt.astimezone(IST)
    return ist_dt.strftime("%Y-%m-%d")


def _format_ist_time(dt: datetime) -> str:
    """Format as human-readable: '2:30 PM today' or '8 AM tomorrow'."""
    now = _now_ist()
    now_key = _ist_day_key(now)
    tomorrow_key = _ist_day_key(now + timedelta(days=1))
    date_key = _ist_day_key(dt)

    ist_dt = dt.astimezone(IST)
    time_str = ist_dt.strftime("%-I:%M %p").replace(":00 ", " ")

    if date_key == now_key:
        return f"{time_str} today"
    if date_key == tomorrow_key:
        return f"{time_str} tomorrow"
    return ist_dt.strftime("%-d %b %-I:%M %p")


def _describe_tat(tat_str: str | None, label: str) -> str | None:
    """Compare a TAT timestamp against current time. Returns pre-computed string."""
    if not tat_str:
        return None
    try:
        tat_date = datetime.fromisoformat(tat_str.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return f"{label}: {tat_str}"

    now = _now_ist()
    diff = tat_date - now
    diff_ms = diff.total_seconds() * 1000

    if diff_ms < -30 * 60 * 1000:
        return (
            f"\u26a0\ufe0f {label}: OVERDUE \u2014 was expected by "
            f"{_format_ist_time(tat_date)} but still not ready. "
            "Acknowledge delay and route to team."
        )
    if diff_ms < 0:
        return f"{label}: expected by {_format_ist_time(tat_date)} (any moment now)"

    diff_hours = round(diff.total_seconds() / 3600, 1)
    if diff_hours < 1:
        diff_min = round(diff.total_seconds() / 60)
        return f"{label}: in ~{diff_min} minutes (by {_format_ist_time(tat_date)})"
    return f"{label}: in ~{diff_hours} hours (by {_format_ist_time(tat_date)})"


def _is_specialist_terminal(status: str | None) -> bool:
    """True when the FieldSpecialist workflow for this collection has ended."""
    if not status:
        return False
    return status.lower().strip() in SPECIALIST_TERMINAL_STATUSES


def _describe_payment_status(raw: str) -> str:
    """Map raw payment status code to human-readable word."""
    code = (raw or "").strip()
    if code in ("0", "unpaid"):
        return "UNPAID"
    if code in ("1", "partial"):
        return "PARTIAL"
    if code in ("2", "paid"):
        return "PAID"
    return raw or "unknown"


# ---------------------------------------------------------------------------
# DYNAMIC CONTEXT BUILDER
# ---------------------------------------------------------------------------

def _build_customer_context(ctx: PipelineContext) -> str:
    """Build customer context string."""
    parts: list[str] = []
    name = ctx.sender_name or "Unknown"
    parts.append(f"Name: {name}")
    if ctx.phone:
        parts.append(f"Phone: {ctx.phone}")
    if ctx.crm_contact:
        if ctx.crm_contact.get("email"):
            parts.append(f"Email: {ctx.crm_contact['email']}")
        if ctx.crm_contact.get("city"):
            parts.append(f"City: {ctx.crm_contact['city']}")
    if not ctx.crm_contact and not ctx.orders:
        parts.append("CRM record: not found (may be a new customer)")
    return "\n".join(parts)


def _build_guard_instructions(guards: GuardResult) -> str:
    """Build guard restriction instructions for the LLM.

    Pre-computes AUTH, PARTNER, and REPORT SUPPRESSION verdicts so the
    LLM can follow them without reasoning about the rules.
    """
    instructions: list[str] = []

    if guards.sensitive_blocked:
        instructions.append(
            "AUTH: Phone does NOT match order owner. "
            "Do NOT share report PDFs, invoices, or detailed test results. "
            "You MAY share: tracking links, ETAs, payment status, payment links."
        )
    else:
        instructions.append("AUTH: Phone matches. Full access granted.")

    if guards.partner_blocked:
        instructions.append(
            "PARTNER ORDER: This is a partner-settled order. "
            "Reports and invoices go to the partner, not the patient. "
            "Politely redirect the customer to their partner/employer."
        )

    if guards.report_suppressed:
        instructions.append(
            "REPORTS BLOCKED: Report delivery is blocked. "
            "Do NOT share report links or PDFs. "
            "Share the payment link if unpaid."
        )

    instructions.append(
        "READ-ONLY: The bot CANNOT perform cancellations, reschedules, or refunds. "
        "For these actions, share self-service links or escalate to a human agent."
    )

    if not guards.can_escalate:
        instructions.append(
            "OUTSIDE OPERATING HOURS: Human agents are unavailable "
            f"({OPERATING_HOURS_START}-{OPERATING_HOURS_END} IST). "
            "Inform the customer and resolve what you can."
        )

    return "\n".join(instructions)


def _build_order_context(ctx: PipelineContext) -> str:
    """Build order context string with pre-computed time comparisons."""
    if not ctx.active_order and not ctx.orders:
        return "No orders found for this customer."

    if not ctx.active_order:
        return f"No active order. {len(ctx.orders)} historical order(s) found."

    order = ctx.active_order
    parts: list[str] = []

    # Basic order info
    order_id = str(order.get("request_id") or order.get("order_id", "N/A"))
    status = order.get("status", "unknown")
    parts.append(f"Order ID: {order_id}")
    parts.append(f"Status: {status}")

    # Payment
    payment_status = order.get("payment_status") or order.get("paymentStatus", "")
    if payment_status:
        parts.append(f"Payment: {_describe_payment_status(payment_status)}")
    payment_link = order.get("payment_link") or order.get("paymentLink")
    if payment_link:
        parts.append(f"Payment link: {payment_link}")
    payment_amount = order.get("payment_amount") or order.get("paymentAmount")
    if payment_amount:
        parts.append(f"Payment amount: \u20b9{payment_amount}")

    # Tracking
    tracking_link = order.get("tracking_link") or order.get("trackingLink")
    if tracking_link:
        parts.append(f"Tracking link: {tracking_link}")

    # Reschedule/Cancel
    change_slot = order.get("change_slot_link") or order.get("changeSlotLink")
    can_reschedule = order.get("can_reschedule", False) or order.get("canReschedule", False)
    if can_reschedule and change_slot:
        parts.append(f"Reschedule: YES \u2014 link: {change_slot}")
    elif can_reschedule:
        parts.append("Reschedule: YES (no link available)")
    else:
        parts.append("Reschedule: NO (team can do manually)")

    can_cancel = order.get("can_cancel", False) or order.get("canCancel", False)
    cancel_link = order.get("cancel_link") or order.get("cancelLink")
    if can_cancel and cancel_link:
        parts.append(f"Cancel: YES \u2014 link: {cancel_link}")
    elif can_cancel:
        parts.append("Cancel: YES (no link available)")

    # TATs
    next_tat = order.get("next_report_tat") or order.get("nextReportTat")
    tat_desc = _describe_tat(next_tat, "Next report")
    if tat_desc:
        parts.append(tat_desc)

    last_tat = order.get("last_report_tat") or order.get("lastReportTat")
    last_desc = _describe_tat(last_tat, "All reports")
    if last_desc:
        parts.append(last_desc)

    # Patient orders with tests and reports
    patient_orders = order.get("orders", [])
    if patient_orders:
        parts.append("\n--- Patient Orders ---")
        for po in patient_orders:
            patient_name = po.get("patient_name") or po.get("patientName", "")
            tests = po.get("tests", [])
            report_link = po.get("report_link") or po.get("reportLink")
            invoice_link = po.get("invoice_link") or po.get("invoiceLink")

            test_details: list[str] = []
            for t in tests:
                t_name = t.get("test_name") or t.get("testName", "")
                ready = t.get("report_ready") or t.get("reportReady", False)
                t_tat = t.get("report_tat") or t.get("reportTat")
                if ready:
                    test_details.append(f"{t_name}: READY")
                elif t_tat:
                    tat_d = _describe_tat(t_tat, "")
                    test_details.append(f"{t_name}: pending ({tat_d})" if tat_d else f"{t_name}: pending")
                else:
                    test_details.append(f"{t_name}: pending")

            total = po.get("total_test_count") or po.get("totalTestCount", len(tests))
            ready_count = po.get("total_report_ready_count") or po.get("totalReportReadyCount", 0)
            parts.append(f"  {patient_name}: {ready_count}/{total} reports ready")

            # Data minimization: sensitive details (test breakdown, report link,
            # invoice link) are injected into the prompt ONLY when no guard blocks
            # them. If the caller's phone doesn't match (sensitive_blocked), the
            # order is partner-settled (partner_blocked), or reports are suppressed
            # (report_suppressed), the bot must not even SEE these fields -- so they
            # never leak into a generated reply.
            sensitive_ok = (
                not ctx.guards.sensitive_blocked
                and not ctx.guards.partner_blocked
                and not ctx.guards.report_suppressed
            )
            if sensitive_ok:
                if test_details:
                    parts.append(f"    Tests: {', '.join(test_details)}")
                if report_link:
                    parts.append(f"    Report: {report_link}")
                if invoice_link:
                    parts.append(f"    Invoice: {invoice_link}")

    # Partner info
    partner_name = order.get("partner_name") or order.get("partnerName")
    if partner_name:
        paid_by_patient = order.get("paid_by_patient", True) or order.get("paidByPatient", True)
        parts.append(f"Partner: {partner_name} (paid by {'patient' if paid_by_patient else 'partner'})")

    # All orders summary (if multiple)
    if len(ctx.orders) > 1:
        parts.append(f"\n--- All Orders ({len(ctx.orders)} total) ---")
        for o in ctx.orders[:5]:
            o_id = o.get("request_id") or o.get("requestId", "")
            o_status = o.get("status", "")
            o_priority = ORDER_PRIORITY.get(o_status, 0)
            parts.append(f"  {o_id}: {o_status} (priority {o_priority})")

    return "\n".join(parts)


def _build_history_context(ctx: PipelineContext) -> str:
    """Format recent conversation history summary."""
    if ctx.message_count > 0:
        return f"This is message #{ctx.message_count + 1} in the conversation."
    return "This is the first message in the conversation."


# ---------------------------------------------------------------------------
# PUBLIC API
# ---------------------------------------------------------------------------

def build_system_prompt(ctx: PipelineContext) -> str:
    """Build the full system prompt with context injection.

    Args:
        ctx: Pipeline context with customer/order/guard data.

    Returns:
        Complete system prompt string.
    """
    dynamic_sections = [
        "\n\n## Guard Restrictions\n" + _build_guard_instructions(ctx.guards),
        "\n\n## Customer Context\n" + _build_customer_context(ctx),
        "\n\n## Order Context\n" + _build_order_context(ctx),
        "\n\n## Conversation State\n" + _build_history_context(ctx),
    ]

    return STATIC_PROMPT + "".join(dynamic_sections)


def build_user_messages(
    ctx: PipelineContext,
    conversation_messages: list[dict[str, Any]] | None = None,
) -> list[dict[str, str]]:
    """Build the message list for the LLM call.

    Includes recent conversation history (if available) plus the current message.
    Tags human agent messages with [Colleague] prefix so the LLM knows
    which assistant messages are its own vs from a human agent.

    Deduplicates: if the last user message in history matches rawMessage,
    don't append it again.

    Args:
        ctx: Pipeline context.
        conversation_messages: Recent messages from Chatwoot API (optional).

    Returns:
        List of role/content message dicts.
    """
    messages: list[dict[str, str]] = []
    max_history = 10  # matches TS MAX_HISTORY_MESSAGES

    if conversation_messages:
        recent = conversation_messages[-max_history:]
        for msg in recent:
            msg_type = msg.get("message_type", 0)
            content = msg.get("content", "")
            if not content:
                continue

            if msg_type == 0:  # incoming (user)
                messages.append({"role": "user", "content": content})
            elif msg_type == 1:  # outgoing (bot or agent)
                # Tag human agent messages with [Colleague] prefix
                # In Chatwoot, bot messages come via agent_bot sender_type
                sender_type = msg.get("sender", {}).get("type", "")
                if sender_type == "agent_bot":
                    messages.append({"role": "assistant", "content": content})
                else:
                    messages.append({
                        "role": "assistant",
                        "content": f"[Colleague] {content}",
                    })

    # Deduplicate: if last user message in history matches current message
    last_user = None
    for m in reversed(messages):
        if m["role"] == "user":
            last_user = m["content"]
            break

    already_in_history = (
        last_user is not None
        and ctx.message_content
        and last_user.strip() == ctx.message_content.strip()
    )

    if ctx.message_content and not already_in_history:
        messages.append({"role": "user", "content": ctx.message_content})

    return messages
