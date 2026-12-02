# 2026 Omnichannel & WhatsApp Support AI Architecture Research

## 1. Why Pure-Prompt Support Bots Fail in Production

Across 2026 production WhatsApp Cloud API, Freshchat, and Chatwoot deployments, the top failure modes are infrastructure and state bugs rather than model intelligence:
1. **Webhook Retry Storms:** Meta Cloud API and Freshchat retry webhooks if synchronous LLM calls exceed timeout thresholds, sending duplicate replies unless deduplicated via atomic Redis `SETNX` locks.
2. **PII Cross-Talk (`AUTH_GATE`):** Customers frequently forward order IDs from family members or third-party partners; without deterministic phone-to-order ownership verification before prompt assembly, LLMs leak private status details.
3. **Human/Bot Collision:** Once a human agent claims a conversation, the bot must deterministically mute (`NEVER_INTERRUPT_HUMAN`) rather than racing the human agent.
4. **Off-Hours False Promises:** Promising "connecting you to an agent now" at 02:00 when no agents are staffed destroys trust; operating-hours awareness must queue morning follow-ups honestly.

## 2. Architecture Applied in `freshchat-bot-public`

- **Multi-Channel Ingress Normalization (`src/channels/adapters.py`):** Decouples Freshchat, Chatwoot, and Meta WhatsApp Cloud payload shapes from core domain guards.
- **7-Stage Deterministic-First Pipeline (`src/domain/pipeline.py`):** Executes HMAC verification, `conv_lock` deduplication, noise/CSAT filtering (`$0` model spend), CRM/OMS enrichment, and 5 hard guards *before* invoking Claude/OpenAI/local LLMs.
- **Offline Simulation & Golden Eval (`bin/bot-demo.py`, `bin/eval-harness.py`):** Enables local verification in seconds with zero external credentials.
