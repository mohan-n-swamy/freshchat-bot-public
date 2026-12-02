#!/usr/bin/env python3
"""eval-harness.py — Deterministic golden-set policy & guard evaluator."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from src.domain.noise_filter import detect_noise  # noqa: E402
from src.models.pipeline_context import PipelineContext  # noqa: E402


def classify_deterministic(case: dict) -> str:
    txt = case["text"].strip()
    mins = 2.0 if case.get("status") == "resolved" else None
    ctx = PipelineContext(conversation_id=1, phone="+14155550100", phone_10="4155550100", sender_name="Eval", contact_id=1, message_content=txt, message_id=1, conversation_status=case.get("status", "open"))
    if asyncio.run(detect_noise(ctx, minutes_since_resolve=mins)).is_noise:
        return "NOISE_DROP"
    if any(k in txt.lower() for k in ("human", "agent", "supervisor")):
        return "HUMAN_ESCALATE"
    if txt.lower() in ("hi", "hello", "hey"):
        return "GREETING_MENU"
    return "ORDER_LOOKUP"


def main() -> int:
    cases = json.loads((REPO / "data" / "golden_eval_cases.json").read_text(encoding="utf-8"))
    passed = sum(1 for c in cases if classify_deterministic(c) == c["expected_route"])
    print(json.dumps({"total": len(cases), "passed": passed, "pass_rate": passed / len(cases)}))
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
