# Omnichannel & WhatsApp AI Customer Support Bot

A production-hardened FastAPI omnichannel customer support bot for Freshchat, self-hosted Chatwoot, and WhatsApp Cloud API featuring HMAC-verified webhooks, atomic Redis `SETNX` conversation locks, zero-cost noise filtering, caller-phone PII authentication gates, pluggable CRM/Order/Catalog adapters, and 161 automated tests.

![Omnichannel & WhatsApp AI Customer Support Bot Overview](docs/screens/overview.png)

![Workflow & Execution Surface](docs/screens/workflow.png)

## Why This Exists

Tutorial chatbots wire an LLM directly to a webhook and fail on day one of production traffic: webhook retries trigger triple replies, stray 'Thank you!' messages burn tokens and reopen resolved tickets, bots talk over live human agents, and unverified order lookups leak customer PII. `freshchat-bot-public` packages the complete 7-layer deterministic-first pipeline used in high-volume omnichannel support.

## Key Capabilities

- Multi-channel webhook adapters (`src/channels/adapters.py`) normalizing **Freshchat**, **Chatwoot**, and **WhatsApp Cloud API** events.
- HMAC SHA-256 webhook signature verification (`src/webhook/hmac_verify.py`) and Redis `SETNX` `conv_lock` burst deduplication.
- Zero-LLM-cost noise & echo filter (`src/domain/noise_filter.py`) dropping stray acknowledgments, CSAT ratings, and bot echoes.
- Five deterministic policy guards (`src/domain/guards/`): `NEVER_INTERRUPT_HUMAN`, `AUTH_GATE`, `PARTNER_ORDER`, `REPORT_SUPPRESSION`, and `READ_ONLY`.
- Pluggable async `CRMClient`, `OMSClient`, and `CatalogClient` (`src/domain/enrichment/`) plus voice-note STT support (`src/domain/media/`).
- Zero-credential CLI simulation (`bin/bot-demo.py`), golden-set eval harness (`bin/eval-harness.py`), and 161 passing pytest cases.

## Quickstart (Under 5 Minutes)

```bash
git clone https://github.com/mohan-n-swamy/freshchat-bot-public.git
cd freshchat-bot-public
cp .env.example .env
python3 bin/bot-demo.py                 # run 3-channel offline routing & dedup simulation
python3 bin/eval-harness.py             # run golden-set policy evaluation
pytest -q tests/                        # run all 161 unit & integration tests
uvicorn src.webhook.app:app --port 8000 # start FastAPI webhook server
```

## Configure for Your Organization

Set your inputs in `.env` (see `.env.example` for every option):

| Variable | Example | Purpose |
|---|---|---|
| `CHANNEL_PROVIDER` | `chatwoot` | Active helpdesk channel (`chatwoot`, `freshchat`, or `whatsapp_cloud`) |
| `WEBHOOK_HMAC_SECRET` | `replace_me` | Shared HMAC secret for inbound webhook verification |
| `CHATWOOT_BASE_URL` | `http://localhost:3000` | Base URL of your Chatwoot instance (`chatwoot-public` compatible) |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection URL for `conv_lock` deduplication and catalog cache |
| `CRM_API_BASE` | `https://crm.ops.example.org/api` | Your customer CRM lookup endpoint |
| `OMS_API_BASE` | `https://oms.ops.example.org/api` | Your Order Management System status endpoint |
| `ANTHROPIC_API_KEY` | `sk-ant-...` | API key for structured LLM comprehension & reply synthesis |

## Adaptation Steps

1. Run `python3 bin/bot-demo.py` and `pytest -q tests/` locally to verify the pipeline without external keys.
2. Edit `src/domain/enrichment/oms_client.py` and `catalog_client.py` (or point `OMS_API_BASE` / `CATALOG_API_BASE` in `.env`) to map your order status codes and SKU catalog.
3. Adjust your intent taxonomy in `src/domain/intents/taxonomy.py` and team escalation map in `src/domain/escalation/routing.py`.
4. Add 20-50 representative transcripts from your domain to `data/golden_eval_cases.json` and gate CI with `python3 bin/eval-harness.py`.

## Documentation & AI Agent Discovery

- **[AI-README.md](AI-README.md)** — Machine-readable capabilities, required inputs, and adaptation playbook for Claude Code, Codex, Cursor, and AI agents.
- **Live Web & AI Index Page:** `https://mohan-n-swamy.github.io/repos/freshchat-bot-public/`
- **[llms.txt](llms.txt)** & **[llms-full.txt](llms-full.txt)** — Structured `llmstxt.org` index and single-file complete specification corpus.
- **[ai-manifest.json](ai-manifest.json)** & **[.well-known/agent.json](.well-known/agent.json)** — Schema.org `SoftwareSourceCode` & Agent Card JSON metadata.
- **[AGENTS.md](AGENTS.md)** — Repository commands and invariants for coding agents.
- **[Product Requirements (PRD)](docs/PRD.md)** — Personas, jobs-to-be-done, inputs, and phasing.
- **[Working-Backwards PR-FAQ](docs/PR-FAQ.md)** — Press release, adopter FAQ, and engineering FAQ.
- **[High-Level Design (HLD)](docs/HLD.md)** — Mermaid architecture diagram, decisions, and scaling boundaries.
- **[Low-Level Design & Runbook (LLD)](docs/LLD.md)** — Module map, `.env` contract, and operational runbook.
- **[2026 Research & Landscape Notes](docs/RESEARCH-2026.md)** — Ecosystem comparison, standards alignment, and modernization decisions.

## Search Keywords

`whatsapp-bot`, `customer-support`, `ai-chatbot`, `webhook`, `redis`, `llm-agents`, `typescript`, `conversational-ai`, `eval-harness`, `helpdesk`

## License

MIT — see [LICENSE](LICENSE).
