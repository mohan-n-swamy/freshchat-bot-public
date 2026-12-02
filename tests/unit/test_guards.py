"""Tests for guards -- auth gate, partner order, report suppression, evaluator."""

from __future__ import annotations

import pytest

from src.domain.guards.auth_gate import check_auth_gate
from src.domain.guards.partner_order import check_partner_order
from src.domain.guards.report_suppress import check_report_suppression
from src.domain.guards.evaluator import evaluate_guards, _is_human_assigned
from src.models.pipeline_context import PipelineContext


# --- AUTH_GATE ---


class TestAuthGate:
    """Tests for phone-match access control."""

    def test_phone_matches_owner(self):
        """Phone matches order owner -> all resources allowed."""
        matches, blocked, reason = check_auth_gate(
            "9876543210",
            "9876543210",
            {"order_id": "BLR123", "status": "confirmed"},
        )
        assert matches is True
        assert len(blocked) == 0
        assert reason == ""

    def test_phone_mismatch(self):
        """Phone mismatch -> sensitive blocked, public allowed."""
        matches, blocked, reason = check_auth_gate(
            "9876543210",
            "9999999999",
            {"order_id": "BLR123", "status": "confirmed"},
        )
        assert matches is False
        assert "report_query" in blocked
        assert "invoice_query" in blocked
        assert "report_disbelief" in blocked
        assert len(blocked) == 3

    def test_no_active_order(self):
        """No active order -> defensive: sensitive blocked."""
        matches, blocked, reason = check_auth_gate(
            "9876543210",
            None,
            None,
        )
        assert matches is False
        assert "report_query" in blocked

    def test_no_owner_phone(self):
        """Owner phone missing -> sensitive blocked."""
        matches, blocked, reason = check_auth_gate(
            "9876543210",
            None,
            {"order_id": "BLR123", "status": "confirmed"},
        )
        assert matches is False
        assert len(blocked) == 3

    def test_owner_phone_with_country_code(self):
        """Owner phone with +91 prefix still matches."""
        matches, blocked, reason = check_auth_gate(
            "9876543210",
            "+919876543210",
            {"order_id": "BLR123", "status": "confirmed"},
        )
        assert matches is True
        assert len(blocked) == 0


# --- PARTNER_ORDER ---


class TestPartnerOrder:
    """Tests for partner-settled order detection."""

    def test_d2c_order(self):
        """D2C order (no partner) -> allow everything."""
        is_blocked, blocked, reason = check_partner_order(
            {"order_id": "BLR123", "partner_name": None, "paid_by_patient": True}
        )
        assert is_blocked is False
        assert len(blocked) == 0

    def test_partner_not_paid_by_patient(self):
        """Partner order, not paid by patient -> block report/invoice."""
        is_blocked, blocked, reason = check_partner_order(
            {
                "order_id": "BLR123",
                "partner_name": "Acme Corp",
                "paid_by_patient": False,
            }
        )
        assert is_blocked is True
        assert "report_query" in blocked
        assert "invoice_query" in blocked

    def test_partner_paid_by_patient(self):
        """Partner order but patient paid -> allow."""
        is_blocked, blocked, reason = check_partner_order(
            {
                "order_id": "BLR123",
                "partner_name": "Acme Corp",
                "paid_by_patient": True,
            }
        )
        assert is_blocked is False
        assert len(blocked) == 0

    def test_no_order(self):
        """No order -> no blocking."""
        is_blocked, blocked, reason = check_partner_order(None)
        assert is_blocked is False


# --- REPORT_SUPPRESSION ---


class TestReportSuppression:
    """Tests for report delivery gating."""

    def test_paid_order(self):
        """Paid order -> allow report."""
        suppressed, reason = check_report_suppression(
            {"order_id": "BLR123", "payment_status": "paid"},
            is_partner_blocked=False,
        )
        assert suppressed is False

    def test_unpaid_order(self):
        """Unpaid order -> suppress report."""
        suppressed, reason = check_report_suppression(
            {"order_id": "BLR123", "payment_status": "unpaid"},
            is_partner_blocked=False,
        )
        assert suppressed is True

    def test_pending_payment(self):
        """Pending payment -> suppress report."""
        suppressed, reason = check_report_suppression(
            {"order_id": "BLR123", "payment_status": "pending"},
            is_partner_blocked=False,
        )
        assert suppressed is True

    def test_partner_blocked(self):
        """Partner-blocked order -> suppress report."""
        suppressed, reason = check_report_suppression(
            {"order_id": "BLR123", "payment_status": "paid"},
            is_partner_blocked=True,
        )
        assert suppressed is True

    def test_no_order(self):
        """No order -> no suppression."""
        suppressed, reason = check_report_suppression(None, False)
        assert suppressed is False


# --- NEVER_INTERRUPT_HUMAN ---


class TestNeverInterruptHuman:
    """Tests for human-assigned conversation detection."""

    def test_no_assignee(self):
        """No assignee -> allow bot."""
        ctx = PipelineContext(
            conversation_id=1, phone="+91", phone_10="",
            sender_name="", contact_id=1, message_content="",
            message_id=1, conversation_status="pending",
            assignee=None,
        )
        assert _is_human_assigned(ctx) is False

    def test_bot_assignee(self):
        """Assignee is an agent_bot -> allow bot."""
        ctx = PipelineContext(
            conversation_id=1, phone="+91", phone_10="",
            sender_name="", contact_id=1, message_content="",
            message_id=1, conversation_status="pending",
            assignee={"id": 1, "type": "agent_bot"},
        )
        assert _is_human_assigned(ctx) is False

    def test_human_assignee(self):
        """Assignee is a human agent -> block bot."""
        ctx = PipelineContext(
            conversation_id=1, phone="+91", phone_10="",
            sender_name="", contact_id=1, message_content="",
            message_id=1, conversation_status="pending",
            assignee={"id": 42, "name": "Agent Smith", "type": "user"},
        )
        assert _is_human_assigned(ctx) is True


# --- EVALUATOR (integration of all guards) ---


class TestGuardEvaluator:
    """Tests for the guard evaluator running all guards together."""

    @pytest.mark.asyncio
    async def test_human_assigned_drops(self):
        """Human-assigned conversation -> guards.allowed = False."""
        ctx = PipelineContext(
            conversation_id=1, phone="+919876543210", phone_10="9876543210",
            sender_name="Test", contact_id=1, message_content="Hi",
            message_id=1, conversation_status="pending",
            assignee={"id": 42, "type": "user"},
        )
        await evaluate_guards(ctx)
        assert ctx.guards.allowed is False
        assert ctx.guards.guard_name == "NEVER_INTERRUPT_HUMAN"

    @pytest.mark.asyncio
    async def test_no_assignee_proceeds(self):
        """No assignee -> guards.allowed = True."""
        ctx = PipelineContext(
            conversation_id=1, phone="+919876543210", phone_10="9876543210",
            sender_name="Test", contact_id=1, message_content="Hi",
            message_id=1, conversation_status="pending",
            assignee=None,
        )
        await evaluate_guards(ctx)
        assert ctx.guards.allowed is True

    @pytest.mark.asyncio
    async def test_partner_settled_order_blocks_report_and_invoice(self):
        """Integration: a partner-settled (paid-by-partner) order must set
        partner_blocked, block report/invoice intents, and suppress reports.

        This is the seam Finding 1 fixed. Under the OLD evaluator contract,
        check_partner_order's tuple was destructured as
        (is_partner, paid_by_patient, partner_redirect). With the NEW contract
        element 2 is a non-empty blocked-intents list (truthy), so the old code
        computed `not paid_by_patient` == False -> partner_blocked stayed False,
        report_suppressed stayed False, and the patient-data guard silently
        weakened. The asserts below therefore FAIL on the old code and pass on
        the corrected destructuring.
        """
        ctx = PipelineContext(
            conversation_id=1, phone="+919876543210", phone_10="9876543210",
            sender_name="Test", contact_id=1, message_content="share my report",
            message_id=1, conversation_status="pending",
            assignee=None,
        )
        # Partner-settled order: partner named, NOT paid by patient, payment paid.
        ctx.active_order = {
            "request_id": "BLR999",
            "partner_name": "Acme Corp",
            "paid_by_patient": False,
            "payment_status": "paid",
        }

        await evaluate_guards(ctx)

        assert ctx.guards.partner_blocked is True
        assert "report_query" in ctx.guards.blocked_intents
        assert "invoice_query" in ctx.guards.blocked_intents
        assert ctx.guards.report_suppressed is True
