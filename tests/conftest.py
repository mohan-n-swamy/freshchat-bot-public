"""Shared test fixtures and sample webhook payloads."""

from __future__ import annotations

import hashlib
import hmac
import os
import time
from typing import Any
from unittest.mock import patch

import pytest


# ---------------------------------------------------------------------------
# Settings env fixture -- pydantic-settings needs these env vars; without them
# get_settings() raises ValidationError in every test that touches production
# code. This fixture sets dummy values for the entire test session.
# ---------------------------------------------------------------------------

_DUMMY_ENV = {
    "CHATWOOT_API_URL": "http://test.chatwoot.local",
    "CHATWOOT_BOT_TOKEN": "test-bot-token",
    "CHATWOOT_ACCOUNT_ID": "1",
    "HMAC_SECRET": "test-hmac-secret",
    "CRM_API_KEY": "test-crm-key",
    "ANTHROPIC_API_KEY": "test-anthropic-key",
}


@pytest.fixture(autouse=True)
def settings_env(monkeypatch):
    """Inject dummy env vars so Settings() validates without real credentials."""
    for key, value in _DUMMY_ENV.items():
        monkeypatch.setenv(key, value)


# --- Sample payloads ---


def make_message_created_payload(
    conversation_id: int = 7890,
    message_id: int = 12345,
    content: str = "Where is my report?",
    message_type: str | int = "incoming",
    phone: str = "+919876543210",
    sender_name: str = "Priya Sharma",
    sender_id: int = 98765,
    status: str = "pending",
    assignee: dict[str, Any] | None = None,
    private: bool = False,
) -> dict[str, Any]:
    """Build a message_created webhook payload."""
    return {
        "event": "message_created",
        "id": message_id,
        "content": content,
        "content_type": "text",
        "message_type": message_type,
        "private": private,
        "source_id": "wamid.HBgMOTE5",
        "created_at": "2026-04-15T10:30:00.000Z",
        "sender": {
            "id": sender_id,
            "name": sender_name,
            "phone_number": phone,
            "custom_attributes": {},
        },
        "account": {"id": 1, "name": "NorthstarOps"},
        "inbox": {"id": 3, "name": "WhatsApp"},
        "conversation": {
            "id": conversation_id,
            "status": status,
            "channel": "Channel::Whatsapp",
            "custom_attributes": {},
            "meta": {
                "sender": {
                    "id": sender_id,
                    "name": sender_name,
                    "phone_number": phone,
                    "custom_attributes": {"city": "Bangalore"},
                    "type": "contact",
                },
                "assignee": assignee,
                "team": None,
            },
            "messages": [
                {
                    "id": message_id,
                    "content": content,
                    "message_type": 0,
                    "created_at": 1713176200,
                }
            ],
            "labels": [],
            "contact_inbox": {"id": 456, "source_id": "919876543210"},
        },
    }


def make_conversation_created_payload(
    conversation_id: int = 7890,
    phone: str = "+919876543210",
    sender_name: str = "Priya Sharma",
    sender_id: int = 98765,
) -> dict[str, Any]:
    """Build a conversation_created webhook payload."""
    return {
        "event": "conversation_created",
        "id": conversation_id,
        "status": "pending",
        "channel": "Channel::Whatsapp",
        "custom_attributes": {},
        "meta": {
            "sender": {
                "id": sender_id,
                "name": sender_name,
                "phone_number": phone,
                "custom_attributes": {},
                "type": "contact",
            },
            "assignee": None,
            "team": None,
        },
        "messages": [],
        "labels": [],
        "contact_inbox": {"id": 456, "source_id": "919876543210"},
        "account": {"id": 1, "name": "NorthstarOps"},
        "inbox": {"id": 3, "name": "WhatsApp"},
    }


def compute_hmac(body: bytes, timestamp: str, secret: str) -> str:
    """Compute the HMAC signature for test payloads."""
    digest = hmac.new(
        secret.encode("utf-8"),
        f"{timestamp}.{body.decode('utf-8')}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"sha256={digest}"


@pytest.fixture
def hmac_secret() -> str:
    """Shared test HMAC secret."""
    return "test-secret-key-12345"


@pytest.fixture
def sample_message_payload() -> dict[str, Any]:
    """Standard message_created payload for tests."""
    return make_message_created_payload()


@pytest.fixture
def sample_conversation_payload() -> dict[str, Any]:
    """Standard conversation_created payload for tests."""
    return make_conversation_created_payload()


@pytest.fixture
def current_timestamp() -> str:
    """Current unix timestamp as string."""
    return str(int(time.time()))
