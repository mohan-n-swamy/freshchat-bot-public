"""FastAPI application for Chatwoot agent-bot webhook receiver.

Endpoints:
    GET  /health  -- Health check (returns {"status": "ok"})
    POST /webhook -- Receives Chatwoot webhooks, verifies HMAC, routes to handler.
                     Pipeline runs as background task to ensure <5s response.
"""

from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator

import sentry_sdk
from fastapi import BackgroundTasks, Depends, FastAPI, Response

from src.config.redis import close_redis, get_redis
from src.config.settings import get_settings
from src.utils.logger import get_logger, new_correlation_id, setup_logging
from src.webhook.handler import route_webhook
from src.webhook.hmac_verify import verify_webhook

logger = get_logger(__name__)


def _init_sentry() -> None:
    """Initialise Sentry if SENTRY_DSN is set; no-op otherwise.

    Called once at boot. Guards against empty-string DSN (pydantic-settings
    loads it as "" when unset, not None).
    """
    dsn = os.environ.get("SENTRY_DSN", "").strip()
    if not dsn:
        logger.debug("SENTRY_DSN not set — Sentry disabled")
        return
    sentry_sdk.init(
        dsn=dsn,
        environment=os.environ.get("SENTRY_ENVIRONMENT", "production"),
        traces_sample_rate=0.1,
        # Patient-facing bot: never let Sentry attach PII (phone, message body,
        # headers) to error events. Explicit > relying on SDK default.
        send_default_pii=False,
    )
    logger.info("Sentry initialised (environment=%s)", os.environ.get("SENTRY_ENVIRONMENT", "production"))


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Startup and shutdown lifecycle."""
    settings = get_settings()
    setup_logging(settings.log_level)
    _init_sentry()
    logger.info("chatwoot-bot starting up")

    # Warm up Redis connection
    await get_redis(settings.redis_url)

    yield

    # Shutdown
    await close_redis()
    logger.info("chatwoot-bot shut down")


app = FastAPI(
    title="chatwoot-bot",
    description="NorthstarOps WhatsApp customer service bot",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/health")
async def health() -> dict[str, str]:
    """Health check endpoint."""
    return {"status": "ok"}


async def _process_in_background(payload: dict[str, Any]) -> None:
    """Run the webhook handler as a background task.

    This is the entry point for background processing. Pipeline errors
    are caught and logged here -- they must not crash the worker.
    """
    try:
        new_correlation_id()
        await route_webhook(payload)
    except Exception:
        logger.exception("Unhandled error in background webhook processing")


@app.post("/webhook")
async def webhook(
    background_tasks: BackgroundTasks,
    body: bytes = Depends(verify_webhook),
) -> Response:
    """Receive and verify a Chatwoot webhook.

    HMAC verification happens synchronously (via verify_webhook dependency).
    Pipeline processing is dispatched as a background task so we respond
    within the 5-second Chatwoot timeout.
    """
    payload = json.loads(body)

    event = payload.get("event", "unknown")
    conversation_id = (
        payload.get("conversation", {}).get("id")
        or payload.get("id")
    )
    logger.info("Webhook received: event=%s, conversation_id=%s", event, conversation_id)

    background_tasks.add_task(_process_in_background, payload)

    return Response(status_code=200, content="ok")
