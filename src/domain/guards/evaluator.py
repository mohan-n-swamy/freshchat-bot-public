"""Guard evaluator -- runs all guards and produces a GuardResult.

Guards (from freshchat-bot):
  - AUTH_GATE: phone-match access control
  - PARTNER_ORDER: partner-settled order detection
  - REPORT_SUPPRESSION: suppress reports if unpaid or partner-blocked
  - READ_ONLY: bot never POSTs cancellations/reschedules/refunds
  - NEVER_INTERRUPT_HUMAN: assignee is non-null and not the bot -> drop
  - canEscalate: within 06:05-22:55 IST
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

import zoneinfo

from src.config.constants import OPERATING_HOURS_END, OPERATING_HOURS_START
from src.domain.guards.auth_gate import check_auth_gate
from src.domain.guards.partner_order import check_partner_order
from src.domain.guards.report_suppress import check_report_suppression
from src.domain.intents.taxonomy import Intent
from src.models.guard_result import GuardResult
from src.models.pipeline_context import PipelineContext

logger = logging.getLogger(__name__)

IST = zoneinfo.ZoneInfo("Asia/Kolkata")

# All known intents -- start with full set, then subtract blocked ones
ALL_INTENTS: set[str] = {intent.value for intent in Intent}


def _is_within_operating_hours() -> bool:
    """Check if current time is within operating hours (IST).

    Operating hours: 06:05 - 22:55 IST.
    """
    now_ist = datetime.now(IST)
    current_time = now_ist.strftime("%H:%M")
    return OPERATING_HOURS_START <= current_time <= OPERATING_HOURS_END


def _is_human_assigned(ctx: PipelineContext) -> bool:
    """Check NEVER_INTERRUPT_HUMAN guard.

    If conversation.meta.assignee is non-null and not the bot,
    the bot should drop the message silently.
    """
    if ctx.assignee is None:
        return False

    # If assignee has a type field indicating it's a bot, allow processing
    assignee_type = ctx.assignee.get("type", "")
    if assignee_type == "agent_bot":
        return False

    # Any other assignee (human agent) -> bot should not interrupt
    return True


async def evaluate_guards(ctx: PipelineContext) -> None:
    """Run all guards and store GuardResult on ctx.

    Modifies ctx.guards in-place.
    """
    result = GuardResult()
    blocked_intents: set[str] = set()
    blocked_reasons: dict[str, str] = {}

    # 1. NEVER_INTERRUPT_HUMAN
    if _is_human_assigned(ctx):
        result.allowed = False
        result.reason = "Human agent assigned -- bot will not interrupt"
        result.guard_name = "NEVER_INTERRUPT_HUMAN"
        # Pipeline checks `not ctx.guards.allowed` to drop the message
        ctx.guards = result
        logger.info(
            "Guard NEVER_INTERRUPT_HUMAN: conversation=%d has human assignee",
            ctx.conversation_id,
        )
        return

    # 2. AUTH_GATE
    # Contract: (phone_matches: bool, blocked_resources: list[str], reason: str)
    phone_matches, auth_blocked_resources, auth_reason = check_auth_gate(
        ctx.phone_10,
        ctx.order_owner_phone,
        ctx.active_order,
    )
    result.sensitive_blocked = not phone_matches
    if auth_blocked_resources:
        blocked_intents.update(auth_blocked_resources)
        blocked_reasons["AUTH_GATE"] = (
            auth_reason
            or f"Phone mismatch -- blocked resources: {auth_blocked_resources}"
        )

    # 3. PARTNER_ORDER
    # Contract: (is_blocked: bool, blocked_intents: list[str], reason: str)
    is_partner_blocked, partner_blocked_intents, partner_reason = (
        check_partner_order(ctx.active_order)
    )
    result.partner_blocked = is_partner_blocked
    if is_partner_blocked:
        blocked_intents.update(partner_blocked_intents)
        blocked_reasons["PARTNER_ORDER"] = (
            partner_reason
            or "Partner-settled order -- report/invoice access blocked"
        )

    # 4. REPORT_SUPPRESSION
    report_suppressed, report_reason = check_report_suppression(
        ctx.active_order,
        is_partner_blocked,
    )
    result.report_suppressed = report_suppressed
    if report_suppressed:
        blocked_reasons["REPORT_SUPPRESSION"] = report_reason

    # 5. READ_ONLY (architectural constraint)
    result.read_only = True

    # 6. canEscalate (operating hours)
    result.can_escalate = _is_within_operating_hours()

    # Compute allowed intents
    result.allowed = True
    result.details = blocked_reasons
    result.blocked_intents = sorted(blocked_intents)
    # The pipeline / LLM layer reads result.sensitive_blocked,
    # result.partner_blocked, result.report_suppressed to adjust behavior.

    ctx.guards = result

    logger.info(
        "Guards evaluated: conversation=%d, blocked=%s, can_escalate=%s",
        ctx.conversation_id,
        list(blocked_intents) if blocked_intents else "none",
        result.can_escalate,
    )
