# AGENTS.md — Omnichannel & WhatsApp AI Customer Support Bot

Read this file first before modifying `freshchat-bot-public`.

## Purpose

A production-hardened FastAPI omnichannel customer support bot for Freshchat, self-hosted Chatwoot, and WhatsApp Cloud API featuring HMAC-verified webhooks, atomic Redis `SETNX` conversation locks, zero-cost noise filtering, caller-phone PII authentication gates, pluggable CRM/Order/Catalog adapters, and 161 automated tests.

## Commands

```bash
python3 bin/bot-demo.py                 # run 3-channel offline routing & dedup simulation
python3 bin/eval-harness.py             # run golden-set policy evaluation
pytest -q tests/                        # run all 161 unit & integration tests
uvicorn src.webhook.app:app --port 8000 # start FastAPI webhook server
```

## Module Map

  - `src/webhook/app.py & handler.py`: FastAPI application, health probe, HMAC verification, and background task dispatch
  - `src/channels/adapters.py`: Webhook normalizers for Freshchat, Chatwoot, WhatsApp Cloud API, and `InMemoryDemoAdapter`
  - `src/domain/pipeline.py`: 7-layer orchestrator with emergency fallback handoff guarantee
  - `src/domain/guards/`: Deterministic `auth_gate`, `partner_order`, `report_suppress`, and human-assignment guards
  - `src/domain/enrichment/`: `CRMClient`, `OMSClient`, `CatalogClient`, and local `KnowledgeBase`
  - `src/domain/llm/`: Prompt builder, provider chain, and post-LLM output validator
  - `bin/bot-demo.py & bin/eval-harness.py`: Zero-credential local simulation and golden-set regression runner
  - `tests/`: 161-test suite covering guards, HMAC, phone normalization, escalation routing, and pipeline recovery

## Invariants

1. Keep all organization names, credentials, domains, and thresholds in `.env` or external config files. Never hardcode company names, host IPs, or secrets in source files.
2. Deterministic business logic belongs in code and lookup tables, not inside LLM prompts.
3. Update `docs/HLD.md`, `docs/LLD.md`, and `.env.example` in the same commit whenever an interface or environment variable changes.
4. Run the repository smoke check and secret scan before opening a pull request.
