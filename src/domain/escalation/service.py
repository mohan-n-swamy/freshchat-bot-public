"""Escalation service -- dedup, operating hours, self-service clear, assign.

Ported faithfully from freshchat-bot src/services/escalation.ts.

Step ordering is CRITICAL -- ported exactly from the TS battle-tested flow:
  1. DEDUP CHECK (read-only -- don't claim yet)
  2. OPERATING HOURS GATE (checked BEFORE claiming dedup key)
     Previously the dedup key was set first, so outside-hours escalations
     permanently silenced the customer for 7 days.
  3. SELF-SERVICE CLEARING (offer links instead of escalating)
  4. CLAIM DEDUP KEY (atomic SET NX -- only after all pre-checks pass)
  5. PRIVATE NOTE (build summary for agent)
  6. ASSIGNMENT (route to team)
  7. STATUS CHANGE (PATCH conversation status to 'open')

Fail-closed: if Redis errors, block escalation (better to skip than
double-escalate).
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import TYPE_CHECKING, Any

import zoneinfo

from src.config.constants import (
    ESCALATED_TTL_SECONDS,
    HANDOFF_TTL_SECONDS,
    OMS_LINK_TEMPLATE,
    OPERATING_HOURS_END,
    OPERATING_HOURS_START,
    CRM_PORTAL_LINK_TEMPLATE,
)
from src.config.redis import get_redis
from src.config.settings import get_settings
from src.utils.phone import mask_phone
from src.domain.escalation.routing import route_escalation
from src.models.pipeline_context import PipelineContext

if TYPE_CHECKING:
    from src.chatwoot_client.client import ChatwootClient

logger = logging.getLogger(__name__)

IST = zoneinfo.ZoneInfo("Asia/Kolkata")


class EscalationService:
    """Handles escalation of conversations to human agents.

    Includes dedup (Redis SET NX), operating hours gate, self-service clearing,
    private note + customer message, and team assignment.
    """

    def __init__(self, client: ChatwootClient) -> None:
        self._client = client
        self._settings = get_settings()

    # -----------------------------------------------------------------
    # 1. DEDUP CHECK -- read-only first (don't claim yet)
    # -----------------------------------------------------------------

    async def _check_already_escalated(self, conversation_id: int) -> bool:
        """Read-only dedup check. Returns True if already escalated."""
        try:
            redis = await get_redis(self._settings.redis_url)
            key = f"escalated:{conversation_id}"
            existing = await redis.get(key)
            if existing:
                logger.info(
                    "[Escalation] Skipping -- already escalated (conversation=%d)",
                    conversation_id,
                )
                return True
            return False
        except Exception:
            logger.exception(
                "[Escalation] Redis dedup check failed -- blocking escalation "
                "to prevent duplicates (conversation=%d)",
                conversation_id,
            )
            # Fail closed: better to skip than double-escalate
            return True

    # -----------------------------------------------------------------
    # 2. OPERATING HOURS GATE
    # -----------------------------------------------------------------

    def _is_within_operating_hours(self) -> bool:
        """Check if current time is within operating hours (IST).

        Hours: 06:05-22:55 IST.  Ported from TS isWithinOperatingHours().
        """
        now_ist = datetime.now(IST)
        current_minutes = now_ist.hour * 60 + now_ist.minute

        start_h, start_m = (int(x) for x in OPERATING_HOURS_START.split(":"))
        end_h, end_m = (int(x) for x in OPERATING_HOURS_END.split(":"))
        start_minutes = start_h * 60 + start_m
        end_minutes = end_h * 60 + end_m

        return start_minutes <= current_minutes <= end_minutes

    # -----------------------------------------------------------------
    # 4. CLAIM DEDUP KEY (atomic SET NX)
    # -----------------------------------------------------------------

    async def _claim_dedup_key(self, conversation_id: int) -> bool:
        """Atomically claim the dedup key. Returns True if claimed."""
        try:
            redis = await get_redis(self._settings.redis_url)
            key = f"escalated:{conversation_id}"
            claimed = await redis.set(
                key, "1", nx=True, ex=ESCALATED_TTL_SECONDS
            )
            if not claimed:
                logger.info(
                    "[Escalation] Skipping -- already escalated (race) "
                    "(conversation=%d)",
                    conversation_id,
                )
                return False
            return True
        except Exception:
            logger.exception(
                "[Escalation] Redis SET NX failed -- blocking to prevent "
                "duplicates (conversation=%d)",
                conversation_id,
            )
            return False

    # -----------------------------------------------------------------
    # 5. PRIVATE NOTE BUILDER
    # -----------------------------------------------------------------

    def _build_private_note(
        self, ctx: PipelineContext, reason: str = ""
    ) -> str:
        """Build a summary private note for the agent.

        Format matches freshchat-bot: Summary, Order, Phone, OMS, CRMPortal.
        """
        order_id = "Unknown"
        if ctx.active_order:
            order_id = str(
                ctx.active_order.get("request_id")
                or ctx.active_order.get("order_id", "Unknown")
            )

        oms_link = OMS_LINK_TEMPLATE.replace("{order_id}", order_id)
        supercrm_link = CRM_PORTAL_LINK_TEMPLATE.replace("{order_id}", order_id)

        phone = ctx.phone or "Unknown"
        return "\n".join([
            f"Summary: {reason or ctx.intent or 'customer_requested'}",
            f"Order: {order_id} | Phone: {phone}",
            f"Reason: {reason or ctx.intent or 'customer_requested'}",
            f"OMS: {oms_link}",
            f"CRMPortal: {supercrm_link}",
        ])

    # -----------------------------------------------------------------
    # Main escalate()
    # -----------------------------------------------------------------

    async def escalate(
        self,
        ctx: PipelineContext,
        reason: str = "",
        private_note: str = "",
        *,
        can_reschedule: bool = False,
        change_slot_link: str = "",
        can_cancel: bool = False,
        cancel_link: str = "",
    ) -> bool:
        """Escalate a conversation to a human agent.

        Returns True if escalation was successfully executed.
        Returns False if:
          - Already escalated (dedup)
          - Outside operating hours
          - Self-service link clears the escalation

        Step order is critical -- see module docstring.
        """
        conversation_id = ctx.conversation_id

        # 1. DEDUP CHECK -- read-only check first (don't claim yet)
        if await self._check_already_escalated(conversation_id):
            return False

        # 2. OPERATING HOURS GATE -- checked BEFORE claiming dedup key.
        # Previously the dedup key was set first, so outside-hours escalations
        # permanently silenced the customer for 7 days.
        if not self._is_within_operating_hours():
            logger.warning(
                "[Escalation] Outside operating hours -- cannot escalate "
                "(conversation=%d, hours=%s-%s IST)",
                conversation_id,
                OPERATING_HOURS_START,
                OPERATING_HOURS_END,
            )
            return False

        # 3. SELF-SERVICE CLEARING
        # Pull from active order if not explicitly passed
        if ctx.active_order and not can_reschedule:
            can_reschedule = bool(ctx.active_order.get("can_reschedule"))
            change_slot_link = ctx.active_order.get("change_slot_link", "") or ""
        if ctx.active_order and not can_cancel:
            can_cancel = bool(ctx.active_order.get("can_cancel"))
            cancel_link = ctx.active_order.get("cancel_link", "") or ""

        if can_reschedule and change_slot_link:
            logger.info(
                "[Escalation] Self-service reschedule available -- sharing "
                "link instead (conversation=%d)",
                conversation_id,
            )
            try:
                await self._client.send_message(
                    conversation_id,
                    f"You can reschedule your appointment here: {change_slot_link}",
                )
            except Exception:
                logger.exception(
                    "[Escalation] Failed to send reschedule link "
                    "(conversation=%d)",
                    conversation_id,
                )
            return False

        if can_cancel and cancel_link:
            logger.info(
                "[Escalation] Self-service cancel available -- sharing "
                "link instead (conversation=%d)",
                conversation_id,
            )
            try:
                await self._client.send_message(
                    conversation_id,
                    f"You can cancel your appointment here: {cancel_link}",
                )
            except Exception:
                logger.exception(
                    "[Escalation] Failed to send cancel link "
                    "(conversation=%d)",
                    conversation_id,
                )
            return False

        # 4. CLAIM DEDUP KEY -- atomic SET NX now that all pre-checks passed.
        # Done AFTER operating hours + self-service checks to avoid
        # permanently silencing the customer when escalation can't proceed.
        if not await self._claim_dedup_key(conversation_id):
            return False

        # 5. PRIVATE NOTE
        note = private_note or self._build_private_note(ctx, reason)
        try:
            await self._client.send_message(
                conversation_id, note, private=True
            )
            logger.info(
                "[Escalation] Private note sent (conversation=%d)",
                conversation_id,
            )
        except Exception:
            logger.exception(
                "[Escalation] Failed to send private note (conversation=%d)",
                conversation_id,
            )
            return False

        # 5b. CUSTOMER MESSAGE -- SKIPPED: the LLM already sends a
        # customer-facing escalation message via send_message action.
        # Sending another one here causes duplicate "Let me connect you
        # with a team member" messages (learned from TS production).

        # 6. ASSIGNMENT -- route to Inside Sales or Central Support
        team = route_escalation(ctx.intent or "catch_all")
        team_id = (
            self._settings.inside_sales_team_id
            if team == "inside_sales"
            else self._settings.central_support_team_id
        )

        try:
            await self._client.assign_conversation(
                conversation_id, team_id=team_id
            )
            logger.info(
                "[Escalation] Assigned conversation=%d to team=%s (id=%d)",
                conversation_id,
                team,
                team_id,
            )
        except Exception:
            logger.exception(
                "[Escalation] Assignment failed (conversation=%d, team=%s)",
                conversation_id,
                team,
            )
            return False

        # 7. STATUS CHANGE to open
        try:
            await self._client.update_conversation(
                conversation_id, status="open"
            )
        except Exception:
            logger.exception(
                "[Escalation] Status update failed (conversation=%d)",
                conversation_id,
            )
            # Non-fatal -- assignment already succeeded

        # 8. AGENT HANDOFF RECORD (for metrics -- non-fatal)
        try:
            redis = await get_redis(self._settings.redis_url)
            import json
            handoff = {
                "escalated_at": datetime.now(IST).isoformat(),
                "team": team,
                "team_id": team_id,
                "intent": reason or ctx.intent or "unknown",
                "had_self_service_links": bool(change_slot_link or cancel_link),
            }
            await redis.set(
                f"agent_handoff:{conversation_id}",
                json.dumps(handoff),
                ex=HANDOFF_TTL_SECONDS,
            )
        except Exception:
            logger.exception(
                "[Escalation] Failed to store handoff record (non-fatal) "
                "(conversation=%d)",
                conversation_id,
            )

        logger.info(
            "[Escalation] Escalation complete (conversation=%d, reason=%s, "
            "phone=%s)",
            conversation_id,
            reason or ctx.intent,
            mask_phone(ctx.phone),
        )
        return True

    async def force_escalate(self, conversation_id: int) -> None:
        """Force-escalate without context (emergency fallback).

        Used when the pipeline crashes and we need to hand off immediately.
        Skips all dedup/hours/self-service checks.
        """
        try:
            await self._client.send_message(
                conversation_id,
                "**Emergency escalation**: Pipeline error. Please review.",
                private=True,
            )
            await self._client.assign_conversation(
                conversation_id,
                team_id=self._settings.central_support_team_id,
            )
            await self._client.update_conversation(
                conversation_id, status="open"
            )
        except Exception:
            logger.exception(
                "Force escalation failed (conversation=%d)", conversation_id
            )
