"""Pydantic models for Chatwoot webhook payloads."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class WebhookSender(BaseModel):
    """Sender (contact) in a webhook payload."""

    id: int
    name: str = ""
    phone_number: str = ""
    custom_attributes: dict[str, Any] = Field(default_factory=dict)


class WebhookAccount(BaseModel):
    """Account reference."""

    id: int
    name: str = ""


class WebhookInbox(BaseModel):
    """Inbox reference."""

    id: int
    name: str = ""


class WebhookMessage(BaseModel):
    """Inline message in a conversation payload."""

    id: int
    content: str = ""
    message_type: int = 0
    created_at: int | str = 0


class ContactInbox(BaseModel):
    """Contact-inbox mapping."""

    id: int = 0
    source_id: str = ""


class ConversationMeta(BaseModel):
    """Meta block inside a conversation payload."""

    sender: WebhookSender | None = None
    assignee: dict[str, Any] | None = None
    team: dict[str, Any] | None = None


class WebhookConversation(BaseModel):
    """Conversation object in a webhook payload."""

    id: int
    status: str = "pending"
    channel: str = ""
    custom_attributes: dict[str, Any] = Field(default_factory=dict)
    meta: ConversationMeta = Field(default_factory=ConversationMeta)
    messages: list[WebhookMessage] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)
    contact_inbox: ContactInbox | None = None


class MessageCreatedPayload(BaseModel):
    """Payload for message_created webhook events."""

    event: str
    id: int
    content: str = ""
    content_type: str = "text"
    message_type: str | int = "incoming"
    private: bool = False
    source_id: str = ""
    created_at: str = ""
    sender: WebhookSender = Field(default_factory=lambda: WebhookSender(id=0))
    account: WebhookAccount = Field(default_factory=lambda: WebhookAccount(id=0))
    inbox: WebhookInbox = Field(default_factory=lambda: WebhookInbox(id=0))
    conversation: WebhookConversation = Field(
        default_factory=lambda: WebhookConversation(id=0)
    )


class ConversationCreatedPayload(BaseModel):
    """Payload for conversation_created webhook events.

    The conversation object IS the top-level payload (not nested).
    """

    event: str
    id: int
    status: str = "pending"
    channel: str = ""
    meta: ConversationMeta = Field(default_factory=ConversationMeta)
    messages: list[WebhookMessage] = Field(default_factory=list)
    contact_inbox: ContactInbox | None = None
    custom_attributes: dict[str, Any] = Field(default_factory=dict)
    labels: list[str] = Field(default_factory=list)
    account: WebhookAccount = Field(default_factory=lambda: WebhookAccount(id=0))
    inbox: WebhookInbox = Field(default_factory=lambda: WebhookInbox(id=0))
