"""Tests for multi-channel webhook normalization (Freshchat, WhatsApp Cloud, Chatwoot) and eval harness."""
import subprocess
import sys
from pathlib import Path

from src.channels.adapters import (
    normalize_chatwoot_webhook,
    normalize_freshchat_webhook,
    normalize_whatsapp_cloud_webhook,
)

REPO = Path(__file__).resolve().parents[2]


def test_freshchat_and_whatsapp_and_chatwoot_normalizers():
    fc = normalize_freshchat_webhook(
        {"actor": {"phone": "+14155550199", "first_name": "Sam"}, "data": {"message": {"id": "m1", "conversation_id": "c1", "message_parts": [{"text": {"content": "Order status"}}]}}}
    )
    assert fc.channel == "freshchat" and fc.text == "Order status"

    wa = normalize_whatsapp_cloud_webhook(
        {"entry": [{"changes": [{"value": {"contacts": [{"profile": {"name": "Nora"}}], "messages": [{"id": "wamid.99", "from": "14155550188", "text": {"body": "Track #123"}}]}}]}]}
    )
    assert wa.channel == "whatsapp_cloud" and wa.message_id == "wamid.99"

    cw = normalize_chatwoot_webhook({"id": 7, "content": "Hello", "conversation": {"id": 42, "meta": {"sender": {"name": "Kai", "phone_number": "+14155550177"}}}})
    assert cw.channel == "chatwoot" and cw.conversation_id == "42"


def test_demo_and_eval_harness_cli():
    d = subprocess.run([sys.executable, str(REPO / "bin" / "bot-demo.py")], capture_output=True, text=True, check=True)
    assert '"processed": 3' in d.stdout
    e = subprocess.run([sys.executable, str(REPO / "bin" / "eval-harness.py")], capture_output=True, text=True, check=True)
    assert '"pass_rate": 1.0' in e.stdout
