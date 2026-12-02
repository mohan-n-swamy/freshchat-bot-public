# High-Level Design (HLD) — Omnichannel & WhatsApp AI Customer Support Bot

A production-hardened FastAPI omnichannel customer support bot for Freshchat, self-hosted Chatwoot, and WhatsApp Cloud API featuring HMAC-verified webhooks, atomic Redis `SETNX` conversation locks, zero-cost noise filtering, caller-phone PII authentication gates, pluggable CRM/Order/Catalog adapters, and 161 automated tests.

## 1. System Topology

```mermaid
flowchart LR
    Ingress["Freshchat / Chatwoot / WhatsApp"] --> HMAC["HMAC Verify + 200 OK"]
    HMAC --> Lock["Redis SETNX conv_lock"]
    Lock --> Noise["Noise & CSAT Filter"]
    Noise --> Enrich["CRM / OMS / Catalog Enricher"]
    Enrich --> Guards["5 Deterministic Policy Guards"]
    Guards -->|"safe free-form"| LLM["Validated LLM Router"]
    Guards -->|"human / complex"| Escalate["Team Queue + Private Note"]
    LLM --> Outbound["Channel Reply Dispatcher"]
```

## 2. Architectural Decisions and Rejected Alternatives

| Decision | Why It Holds | Rejected Alternative |
|---|---|---|
| Deterministic guards before and after the LLM | Guarantees `NEVER_INTERRUPT_HUMAN`, `AUTH_GATE`, and operating-hours behavior regardless of model temperature or prompt phrasing. | Single end-to-end tool-calling agent prompt |
| Per-conversation Redis `SETNX` TTL lock (`conv_lock:{id}`) | Prevents concurrent LLM calls when a user sends 4 short WhatsApp messages in 3 seconds or when a BSP retries delivery. | Stateless per-request webhook handlers |
| Pluggable `CRMClient` / `OMSClient` / `CatalogClient` enrichment | Separates external HTTP schemas from core guard and escalation logic so any e-commerce, logistics, or service team can wire their own APIs in one afternoon. | Inline SQL or vendor SDK calls scattered across prompt builders |

## 3. Data Flow and Failure Boundaries

1. **Configuration Boundary:** Startup validates `.env` variables and declarative config schemas before accepting traffic or running scheduled jobs.
2. **Adapter Boundary:** External services (databases, chat channels, HRMS, warehouses, or LLM providers) sit behind explicit adapter modules so failures stay isolated and testable with local mocks.
3. **Observability and Audit:** State transitions and job executions emit structured logs and deterministic status records rather than mutating state silently.

## 4. Scaling Notes

- **1x to 10x load:** Single-node Docker Compose or process supervisor handles standard team workloads with indexed database queries and bounded worker concurrency.
- **First bottleneck at 10x+:** High-frequency webhook or batch ingestion queues; mitigate by separating the stateless HTTP receiver from background worker processes sharing Redis or PostgreSQL locks.
