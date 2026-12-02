#!/usr/bin/env python3
"""bot-demo.py — Zero-Redis, zero-API-key offline simulation of Omnichannel Support Bot routing & dedup."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from src.channels.adapters import (  # noqa: E402
    normalize_chatwoot_webhook,
    normalize_freshchat_webhook,
    normalize_whatsapp_cloud_webhook,
)
from src.domain.noise_filter import detect_noise  # noqa: E402
from src.models.pipeline_context import PipelineContext  # noqa: E402

SAMPLE_WEBHOOKS = [
    ("freshchat", False, {"actor": {"phone": "+14155550101", "first_name": "Maya"}, "data": {"message": {"id": "fc-1", "conversation_id": "c-100", "message_parts": [{"text": {"content": "Hi, where is order #884210?"}}]}}}),
    ("whatsapp", True, {"entry": [{"changes": [{"value": {"contacts": [{"profile": {"name": "Liam"}}], "messages": [{"id": "wamid.1", "from": "14155550102", "text": {"body": "thank you"}}]}}]}]}),
    ("chatwoot", False, {"id": 901, "content": "Please connect me to a human supervisor", "conversation": {"id": 77, "meta": {"sender": {"name": "Elena", "phone_number": "+14155550103"}}}}),
]

seen_locks: set[str] = set()
report = []
for kind, was_resolved, payload in SAMPLE_WEBHOOKS:
    ev = (
        normalize_freshchat_webhook(payload) if kind == "freshchat"
        else normalize_whatsapp_cloud_webhook(payload) if kind == "whatsapp"
        else normalize_chatwoot_webhook(payload)
    )
    lock_key = f"conv_lock:{ev.channel}:{ev.conversation_id}:{ev.message_id}"
    if lock_key in seen_locks:
        decision = "DROPPED_DUPLICATE"
    else:
        seen_locks.add(lock_key)
        ctx = PipelineContext(conversation_id=1, phone="+14155550100", phone_10="4155550100", sender_name=ev.sender_name, contact_id=1, message_content=ev.text, message_id=1, conversation_status="resolved" if was_resolved else "open")
        noise = asyncio.run(detect_noise(ctx, minutes_since_resolve=2.0 if was_resolved else None))
        if noise.is_noise:
            decision = f"NOISE_FILTER ({noise.noise_type})"
        elif "human" in ev.text.lower() or "supervisor" in ev.text.lower():
            decision = "DETERMINISTIC_ESCALATE_TO_TEAM"
        else:
            decision = "ENRICH_ORDER_AND_RESPOND"
    report.append({"channel": ev.channel, "conversation_id": ev.conversation_id, "text": ev.text, "decision": decision})

print(json.dumps({"demo": "freshchat-bot-public", "processed": len(report), "decisions": report}, indent=2))
