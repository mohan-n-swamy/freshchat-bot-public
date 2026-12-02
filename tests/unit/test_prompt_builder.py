"""Tests for prompt_builder data-minimization (Finding 2).

The built system prompt must NOT contain sensitive order detail (test
breakdown, report link, invoice link) when any guard blocks it:
  - sensitive_blocked (AUTH_GATE phone mismatch)
  - partner_blocked   (PARTNER_ORDER partner-settled)
  - report_suppressed (REPORT_SUPPRESSION unpaid / partner)

When no guard blocks, those links are present (control case).
"""

from __future__ import annotations

import pytest

from src.domain.llm.prompt_builder import build_system_prompt
from src.models.guard_result import GuardResult
from src.models.pipeline_context import PipelineContext

REPORT_LINK = "https://reports.example.com/r/SECRET-REPORT-123"
INVOICE_LINK = "https://invoices.example.com/i/SECRET-INVOICE-456"


def _ctx_with_links(guards: GuardResult) -> PipelineContext:
    """Build a ctx whose active order carries a patient sub-order with links."""
    ctx = PipelineContext(
        conversation_id=1, phone="+919876543210", phone_10="9876543210",
        sender_name="Test", contact_id=1, message_content="share my report",
        message_id=1, conversation_status="pending",
        assignee=None,
    )
    ctx.active_order = {
        "request_id": "BLR999",
        "status": "report_ready",
        "payment_status": "paid",
        "orders": [
            {
                "patient_name": "Patient A",
                "tests": [
                    {"test_name": "CBC", "report_ready": True},
                ],
                "report_link": REPORT_LINK,
                "invoice_link": INVOICE_LINK,
                "total_test_count": 1,
                "total_report_ready_count": 1,
            }
        ],
    }
    ctx.orders = [ctx.active_order]
    ctx.guards = guards
    return ctx


def test_links_present_when_no_guard_blocks():
    """Control: clean guards -> report + invoice links injected into prompt."""
    ctx = _ctx_with_links(GuardResult())
    prompt = build_system_prompt(ctx)
    assert REPORT_LINK in prompt
    assert INVOICE_LINK in prompt
    assert "CBC: READY" in prompt


@pytest.mark.parametrize(
    "blocked_flag",
    ["sensitive_blocked", "partner_blocked", "report_suppressed"],
)
def test_links_absent_when_guard_blocks(blocked_flag: str):
    """Any blocking guard -> report link, invoice link, test details all absent."""
    guards = GuardResult()
    setattr(guards, blocked_flag, True)
    ctx = _ctx_with_links(guards)

    prompt = build_system_prompt(ctx)

    assert REPORT_LINK not in prompt
    assert INVOICE_LINK not in prompt
    # Test detail breakdown is also withheld.
    assert "CBC: READY" not in prompt
