"""Pipeline context dataclass -- mutable state passed through all layers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from src.models.guard_result import GuardResult


@dataclass
class PipelineContext:
    """Mutable context passed through every pipeline layer.

    Required fields are set at init from the webhook payload.
    Optional fields are populated by successive layers.
    """

    # --- Required (set at parse) ---
    conversation_id: int
    phone: str  # E.164 format (+91XXXXXXXXXX)
    phone_10: str  # 10-digit for CRM lookups
    sender_name: str
    contact_id: int
    message_content: str
    message_id: int
    conversation_status: str
    assignee: dict[str, Any] | None = None

    # --- Set by normalizer ---
    order_id: str | None = None
    order_owner_phone: str | None = None

    # --- Set by enrichment ---
    active_order: dict[str, Any] | None = None
    orders: list[dict[str, Any]] = field(default_factory=list)
    crm_contact: dict[str, Any] | None = None

    # --- Set by guards ---
    guards: GuardResult = field(default_factory=GuardResult)

    # --- Set by LLM ---
    intent: str | None = None
    llm_response: dict[str, Any] | None = None
    actions: list[dict[str, Any]] = field(default_factory=list)

    # --- Tracking ---
    message_count: int = 0
    clarifying_question_count: int = 0
