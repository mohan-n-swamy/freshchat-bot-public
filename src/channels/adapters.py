"""Omnichannel ingress/egress adapters normalizing Freshchat, Chatwoot, WhatsApp Cloud API, and offline demo events."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class NormalizedInboundEvent:
    channel: str
    conversation_id: str
    message_id: str
    sender_phone: str
    sender_name: str
    text: str
    assigned_to_human: bool = False


class ChannelOutboundAdapter(Protocol):
    async def send_reply(self, conversation_id: str, text: str) -> None: ...
    async def add_private_note(self, conversation_id: str, note: str) -> None: ...
    async def handoff_to_team(self, conversation_id: str, team_id: str, reason: str) -> None: ...


def normalize_freshchat_webhook(body: dict) -> NormalizedInboundEvent:
    data = body.get("data", {}).get("message", body)
    msg_parts = data.get("message_parts", [])
    text = " ".join(p.get("text", {}).get("content", "") for p in msg_parts if "text" in p).strip()
    actor = body.get("actor", {})
    return NormalizedInboundEvent(
        channel="freshchat",
        conversation_id=str(data.get("conversation_id", "")),
        message_id=str(data.get("id", "")),
        sender_phone=str(actor.get("phone", "")),
        sender_name=str(actor.get("first_name", "Customer")),
        text=text or str(data.get("content", "")),
        assigned_to_human=bool(data.get("assigned_agent_id")),
    )


def normalize_whatsapp_cloud_webhook(body: dict) -> NormalizedInboundEvent:
    entry = (body.get("entry") or [{}])[0]
    change = (entry.get("changes") or [{}])[0].get("value", {})
    msg = (change.get("messages") or [{}])[0]
    contact = (change.get("contacts") or [{}])[0]
    return NormalizedInboundEvent(
        channel="whatsapp_cloud",
        conversation_id=str(msg.get("from", "")),
        message_id=str(msg.get("id", "")),
        sender_phone=str(msg.get("from", "")),
        sender_name=str(contact.get("profile", {}).get("name", "WhatsApp User")),
        text=str(msg.get("text", {}).get("body", "")),
        assigned_to_human=False,
    )


def normalize_chatwoot_webhook(body: dict) -> NormalizedInboundEvent:
    conv = body.get("conversation", {})
    meta = conv.get("meta", {})
    sender = meta.get("sender", {}) or body.get("sender", {})
    return NormalizedInboundEvent(
        channel="chatwoot",
        conversation_id=str(conv.get("id", "")),
        message_id=str(body.get("id", "")),
        sender_phone=str(sender.get("phone_number", "")),
        sender_name=str(sender.get("name", "Customer")),
        text=str(body.get("content", "")),
        assigned_to_human=bool(meta.get("assignee")),
    )


@dataclass
class InMemoryDemoAdapter:
    sent_replies: list[tuple[str, str]] = field(default_factory=list)
    private_notes: list[tuple[str, str]] = field(default_factory=list)
    handoffs: list[tuple[str, str, str]] = field(default_factory=list)

    async def send_reply(self, conversation_id: str, text: str) -> None:
        self.sent_replies.append((conversation_id, text))

    async def add_private_note(self, conversation_id: str, note: str) -> None:
        self.private_notes.append((conversation_id, note))

    async def handoff_to_team(self, conversation_id: str, team_id: str, reason: str) -> None:
        self.handoffs.append((conversation_id, team_id, reason))
