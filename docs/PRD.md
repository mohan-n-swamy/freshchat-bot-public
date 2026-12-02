# Product Requirements Document — Omnichannel & WhatsApp AI Customer Support Bot

A production-hardened FastAPI omnichannel customer support bot for Freshchat, self-hosted Chatwoot, and WhatsApp Cloud API featuring HMAC-verified webhooks, atomic Redis `SETNX` conversation locks, zero-cost noise filtering, caller-phone PII authentication gates, pluggable CRM/Order/Catalog adapters, and 161 automated tests.

## 1. Problem

Tutorial chatbots wire an LLM directly to a webhook and fail on day one of production traffic: webhook retries trigger triple replies, stray 'Thank you!' messages burn tokens and reopen resolved tickets, bots talk over live human agents, and unverified order lookups leak customer PII. `freshchat-bot-public` packages the complete 7-layer deterministic-first pipeline used in high-volume omnichannel support.

## 2. Users and Jobs-to-be-Done

| Persona | Job-to-be-Done |
|---|---|
| Support Engineering Team | Deploy an AI front-line bot on Chatwoot, Freshchat, or WhatsApp Cloud that resolves routine order/catalog questions and hands edge cases to the right specialist queue. |
| Security & Privacy Lead | Enforce caller-phone ownership checks (`AUTH_GATE`) and PII-masked structured logging outside the LLM prompt. |
| AI Quality Owner | Gate prompt and routing changes against deterministic golden test cases (`bin/eval-harness.py`) and 161 unit/integration tests. |

## 3. Core Capabilities

- Multi-channel webhook adapters (`src/channels/adapters.py`) normalizing **Freshchat**, **Chatwoot**, and **WhatsApp Cloud API** events.
- HMAC SHA-256 webhook signature verification (`src/webhook/hmac_verify.py`) and Redis `SETNX` `conv_lock` burst deduplication.
- Zero-LLM-cost noise & echo filter (`src/domain/noise_filter.py`) dropping stray acknowledgments, CSAT ratings, and bot echoes.
- Five deterministic policy guards (`src/domain/guards/`): `NEVER_INTERRUPT_HUMAN`, `AUTH_GATE`, `PARTNER_ORDER`, `REPORT_SUPPRESSION`, and `READ_ONLY`.
- Pluggable async `CRMClient`, `OMSClient`, and `CatalogClient` (`src/domain/enrichment/`) plus voice-note STT support (`src/domain/media/`).
- Zero-credential CLI simulation (`bin/bot-demo.py`), golden-set eval harness (`bin/eval-harness.py`), and 161 passing pytest cases.

## 4. Configurable Inputs

Adopters configure the system for their own organization without editing core application logic:

| Variable | Default / Example | Purpose |
|---|---|---|
| `CHANNEL_PROVIDER` | `chatwoot` | Active helpdesk channel (`chatwoot`, `freshchat`, or `whatsapp_cloud`) |
| `WEBHOOK_HMAC_SECRET` | `replace_me` | Shared HMAC secret for inbound webhook verification |
| `CHATWOOT_BASE_URL` | `http://localhost:3000` | Base URL of your Chatwoot instance (`chatwoot-public` compatible) |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection URL for `conv_lock` deduplication and catalog cache |
| `CRM_API_BASE` | `https://crm.ops.example.org/api` | Your customer CRM lookup endpoint |
| `OMS_API_BASE` | `https://oms.ops.example.org/api` | Your Order Management System status endpoint |
| `ANTHROPIC_API_KEY` | `sk-ant-...` | API key for structured LLM comprehension & reply synthesis |

## 5. Phasing and Stability Exit Criteria

1. **Phase 1 (Local Synthetic Run):** Clone the repository, copy `.env.example` to `.env`, and run the quickstart commands against synthetic seed data. Exit criterion: smoke checks pass with zero external credentials.
2. **Phase 2 (Read-Only Shadow Wiring):** Connect read-only credentials or webhook listeners in shadow/dry-run mode. Exit criterion: 100 consecutive events or queries reconcile cleanly against source records.
3. **Phase 3 (Production Cutover):** Enable live writes, alerts, or routing behind bounded retry and idempotency guards.

## 6. Non-Goals

- Shipping organization-specific business rules hardcoded in application source.
- Storing credentials, personal customer records, or tenant URLs inside version control.
- Replacing deterministic validation or arithmetic with unconstrained model prompts.
