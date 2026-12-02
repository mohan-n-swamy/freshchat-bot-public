"""Guard evaluation result dataclass."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class GuardResult:
    """Result of running all guards on a pipeline context.

    Attributes:
        allowed: Whether the bot should proceed with processing.
        reason: Human-readable reason if blocked.
        guard_name: Which guard triggered the block (if any).
        sensitive_blocked: Whether sensitive resources are blocked (AUTH_GATE).
        report_suppressed: Whether report delivery is suppressed.
        partner_blocked: Whether this is a partner order blocking report/invoice.
        read_only: Architectural constraint -- bot never POSTs mutations.
        can_escalate: Whether escalation is allowed (operating hours).
        blocked_intents: Intent names blocked by any guard (auth/partner).
        details: Additional guard-specific metadata.
    """

    allowed: bool = True
    reason: str = ""
    guard_name: str = ""
    sensitive_blocked: bool = False
    report_suppressed: bool = False
    partner_blocked: bool = False
    read_only: bool = True
    can_escalate: bool = True
    blocked_intents: list[str] = field(default_factory=list)
    details: dict[str, str] = field(default_factory=dict)
