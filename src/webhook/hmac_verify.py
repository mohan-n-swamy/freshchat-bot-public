"""HMAC-SHA256 webhook signature verification.

FastAPI dependency that reads raw body, verifies the Chatwoot HMAC signature,
and enforces timestamp replay protection (300s window).
"""

from __future__ import annotations

import hashlib
import hmac
import time

from fastapi import HTTPException, Request

from src.config.constants import HMAC_TIMESTAMP_TOLERANCE_SECONDS
from src.utils.logger import get_logger

logger = get_logger(__name__)


def verify_signature(
    body: bytes, timestamp: str, signature: str, secret: str
) -> bool:
    """Verify Chatwoot HMAC-SHA256 webhook signature.

    Args:
        body: Raw request body bytes.
        timestamp: Value of X-Chatwoot-Timestamp header.
        signature: Value of X-Chatwoot-Signature header (e.g. "sha256=abc123...").
        secret: The AgentBot's secret token.

    Returns:
        True if signature is valid.
    """
    expected = hmac.new(
        secret.encode("utf-8"),
        f"{timestamp}.{body.decode('utf-8', errors='replace')}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(f"sha256={expected}", signature)


async def verify_webhook(request: Request) -> bytes:
    """FastAPI dependency: verify HMAC signature and return raw body.

    Reads headers:
        X-Chatwoot-Signature: sha256=<hex_digest>
        X-Chatwoot-Timestamp: Unix timestamp (seconds) as string

    Raises:
        HTTPException 401 on missing headers, expired timestamp, or bad signature.

    Returns:
        Raw request body bytes on success.
    """
    # Import here to avoid circular import at module level
    from src.config.settings import get_settings

    settings = get_settings()

    signature = request.headers.get("X-Chatwoot-Signature", "")
    timestamp = request.headers.get("X-Chatwoot-Timestamp", "")

    if not signature:
        logger.warning("Webhook rejected: missing X-Chatwoot-Signature header")
        raise HTTPException(status_code=401, detail="Missing signature")

    if not timestamp:
        logger.warning("Webhook rejected: missing X-Chatwoot-Timestamp header")
        raise HTTPException(status_code=401, detail="Missing timestamp")

    # Replay protection: reject timestamps older than tolerance
    try:
        ts = int(timestamp)
    except ValueError:
        logger.warning("Webhook rejected: non-numeric timestamp")
        raise HTTPException(status_code=401, detail="Invalid timestamp")

    now = int(time.time())
    if abs(now - ts) > HMAC_TIMESTAMP_TOLERANCE_SECONDS:
        logger.warning(
            "Webhook rejected: timestamp too old (delta=%ds)", abs(now - ts)
        )
        raise HTTPException(status_code=401, detail="Timestamp expired")

    body = await request.body()

    if not verify_signature(body, timestamp, signature, settings.hmac_secret):
        logger.warning("Webhook rejected: HMAC signature mismatch")
        raise HTTPException(status_code=401, detail="Invalid signature")

    return body
