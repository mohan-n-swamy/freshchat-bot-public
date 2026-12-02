"""Pydantic models for Chatwoot API request/response shapes."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


# --- Request models ---


class SendMessageRequest(BaseModel):
    """POST /conversations/{id}/messages"""

    content: str
    message_type: str = "outgoing"
    private: bool = False


class AssignConversationRequest(BaseModel):
    """POST /conversations/{id}/assignments"""

    assignee_id: int | None = None
    team_id: int | None = None


class UpdateConversationRequest(BaseModel):
    """PATCH /conversations/{id}"""

    status: str | None = None
    priority: str | None = None
    custom_attributes: dict[str, Any] | None = None


class UpdateContactRequest(BaseModel):
    """PATCH /contacts/{id}"""

    name: str | None = None
    phone_number: str | None = None
    custom_attributes: dict[str, Any] | None = None


# --- Response models ---


class MessageResponse(BaseModel):
    """Response from send_message."""

    id: int = 0
    content: str = ""
    message_type: int | str = 0
    private: bool = False
    created_at: int | str = 0


class ConversationResponse(BaseModel):
    """Response from update_conversation."""

    id: int = 0
    status: str = ""
    custom_attributes: dict[str, Any] = Field(default_factory=dict)


class AssignmentResponse(BaseModel):
    """Response from assign_conversation."""

    success: bool = True


class ContactResponse(BaseModel):
    """Response from update_contact."""

    id: int = 0
    name: str = ""
    phone_number: str = ""
    custom_attributes: dict[str, Any] = Field(default_factory=dict)
