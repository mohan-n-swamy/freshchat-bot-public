# Low-Level Design (LLD) & Operations Runbook — Omnichannel & WhatsApp AI Customer Support Bot

This document defines the module responsibilities, environment contract, and operational procedures for `freshchat-bot-public`.

## 1. Module and File Inventory

| Path | Responsibility |
|---|---|
| `src/webhook/app.py & handler.py` | FastAPI application, health probe, HMAC verification, and background task dispatch |
| `src/channels/adapters.py` | Webhook normalizers for Freshchat, Chatwoot, WhatsApp Cloud API, and `InMemoryDemoAdapter` |
| `src/domain/pipeline.py` | 7-layer orchestrator with emergency fallback handoff guarantee |
| `src/domain/guards/` | Deterministic `auth_gate`, `partner_order`, `report_suppress`, and human-assignment guards |
| `src/domain/enrichment/` | `CRMClient`, `OMSClient`, `CatalogClient`, and local `KnowledgeBase` |
| `src/domain/llm/` | Prompt builder, provider chain, and post-LLM output validator |
| `bin/bot-demo.py & bin/eval-harness.py` | Zero-credential local simulation and golden-set regression runner |
| `tests/` | 161-test suite covering guards, HMAC, phone normalization, escalation routing, and pipeline recovery |

## 2. Environment Variable Contract

| Variable | Default / Example | Required | Description |
|---|---|---|---|
| `CHANNEL_PROVIDER` | `chatwoot` | Yes | Active helpdesk channel (`chatwoot`, `freshchat`, or `whatsapp_cloud`) |
| `WEBHOOK_HMAC_SECRET` | `replace_me` | Yes | Shared HMAC secret for inbound webhook verification |
| `CHATWOOT_BASE_URL` | `http://localhost:3000` | Yes | Base URL of your Chatwoot instance (`chatwoot-public` compatible) |
| `REDIS_URL` | `redis://localhost:6379/0` | Yes | Redis connection URL for `conv_lock` deduplication and catalog cache |
| `CRM_API_BASE` | `https://crm.ops.example.org/api` | Yes | Your customer CRM lookup endpoint |
| `OMS_API_BASE` | `https://oms.ops.example.org/api` | Yes | Your Order Management System status endpoint |
| `ANTHROPIC_API_KEY` | `sk-ant-...` | Yes | API key for structured LLM comprehension & reply synthesis |

## 3. Extension Recipe

1. Run `python3 bin/bot-demo.py` and `pytest -q tests/` locally to verify the pipeline without external keys.
2. Edit `src/domain/enrichment/oms_client.py` and `catalog_client.py` (or point `OMS_API_BASE` / `CATALOG_API_BASE` in `.env`) to map your order status codes and SKU catalog.
3. Adjust your intent taxonomy in `src/domain/intents/taxonomy.py` and team escalation map in `src/domain/escalation/routing.py`.
4. Add 20-50 representative transcripts from your domain to `data/golden_eval_cases.json` and gate CI with `python3 bin/eval-harness.py`.

## 4. Operations Runbook

### 1. Run offline multi-channel simulation

```bash
python3 bin/bot-demo.py
```

### 2. Run full pytest & golden eval gates

```bash
python3 bin/eval-harness.py && pytest -q tests/
```

### 3. Deploy with Docker Compose alongside Redis

```bash
docker compose -f deploy/docker-compose.yml up -d --build
```
