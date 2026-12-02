# DOCTRINE Baseline — Inherited / Upstream Exceptions

Recorded on 2026-12-01 during clean-room open-source generalization (`oss-publish`).
All secrets/credentials were verified clean via `gitleaks detect --no-git` and `leak-gate.py`.
Remaining static `doctrine-check.sh` hits below come from inherited upstream test fixtures or legacy migration schemas:

```text
BLOCK  E13    possible hardcoded credential:
         tests/integration/test_webhook_handler.py:38:HMAC_SECRET = "test-secret-key-12345"
```
