"""Pipeline orchestrator -- chains all domain layers in order.

Layers:
  1. Parse -- extract fields from webhook payload into PipelineContext
  2. Normalize -- phone + order ID normalization
  3. Noise filter -- detect CSAT patterns, bot echoes, stray ACKs
  4. Enrich -- CRM/OMS lookup, active order selection
  5. Guards -- AUTH_GATE, PARTNER_ORDER, REPORT_SUPPRESSION, READ_ONLY, NEVER_INTERRUPT_HUMAN
  6. LLM -- intent recognition, response generation, validation
  7. Execute -- send message, escalate, resolve, private note

Emergency fallback: if any layer throws an unhandled exception,
send a generic "connecting you to an agent" message and escalate.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from src.config.constants import MAX_BOT_MESSAGES_BEFORE_ESCALATION
from src.domain.actions.executor import execute_actions
from src.domain.enrichment.enricher import enrich
from src.domain.escalation.service import EscalationService
from src.domain.guards.evaluator import evaluate_guards
from src.domain.llm.handler import handle_llm
from src.domain.noise_filter import detect_noise
from src.domain.normalizer import normalize
from src.models.pipeline_context import PipelineContext
from src.utils.phone import mask_phone, to_10_digit, to_e164

if TYPE_CHECKING:
    from src.chatwoot_client.client import ChatwootClient

logger = logging.getLogger(__name__)

# Ported from TS: last-resort message when any pipeline layer throws
EMERGENCY_MESSAGE = "Let me connect you with a team member who can help."


def _parse_payload(payload: dict) -> PipelineContext:
    """Extract fields from the webhook payload into PipelineContext."""
    conversation = payload.get("conversation", {})
    meta = conversation.get("meta", {})
    sender_meta = meta.get("sender", {})
    sender = payload.get("sender", {})

    phone_raw = sender_meta.get("phone_number", "") or sender.get(
        "phone_number", ""
    )
    name = sender_meta.get("name", "") or sender.get("name", "")

    return PipelineContext(
        conversation_id=conversation.get("id", 0),
        phone=to_e164(phone_raw),
        phone_10=to_10_digit(phone_raw),
        sender_name=name,
        contact_id=sender.get("id", 0),
        message_content=payload.get("content", ""),
        message_id=payload.get("id", 0),
        conversation_status=conversation.get("status", "pending"),
        assignee=meta.get("assignee"),
    )


async def run_pipeline(payload: dict, client: ChatwootClient) -> None:
    """Full message processing pipeline.

    Args:
        payload: Raw webhook payload dict (already JSON-parsed).
        client: ChatwootClient for API calls.
    """
    ctx: PipelineContext | None = None
    conversation_id: int = 0
    conv_lock_key: str = ""

    try:
        # 1. Parse
        ctx = _parse_payload(payload)
        conversation_id = ctx.conversation_id
        logger.info(
            "Pipeline start: conversation=%d, phone=%s, message_id=%d",
            ctx.conversation_id,
            mask_phone(ctx.phone_10),
            ctx.message_id,
        )

        # ── Conversation lock ───────────────────────────────────────────
        # Prevents parallel LLM calls for the same conversation when
        # customer sends rapid-fire messages. TTL covers p95 pipeline
        # execution (CRM fetch + LLM call + action execution).
        # Ported from TS webhook-validator.ts conv_lock logic.
        from src.config.redis import get_redis
        from src.config.settings import get_settings
        from src.config.constants import CONV_LOCK_TTL
        _settings = get_settings()
        _redis = await get_redis(_settings.redis_url)
        conv_lock_key = f"conv_lock:{conversation_id}"
        claimed = await _redis.set(
            conv_lock_key,
            str(ctx.message_id or "1"),
            ex=CONV_LOCK_TTL,
            nx=True,
        )
        if not claimed:
            logger.debug(
                "Conversation %d lock active — dropping rapid-fire message",
                conversation_id,
            )
            return
        # ────────────────────────────────────────────────────────────────

        # 2. Normalize
        await normalize(ctx)

        # 2b. Voice note transcription (multimodal)
        # If message has audio attachment, download + transcribe via Groq STT
        attachments = payload.get("attachments") or payload.get("conversation", {}).get("attachments") or []
        for att in attachments:
            content_type = att.get("file_type", "") or att.get("content_type", "")
            data_url = att.get("data_url", "")
            if content_type and "audio" in content_type and data_url:
                try:
                    from src.domain.media.downloader import download_attachment
                    from src.domain.media.stt_client import transcribe_audio

                    media = await download_attachment(
                        data_url,
                        _settings.chatwoot_bot_token,
                        _settings.chatwoot_api_url,
                    )
                    if media is None:
                        logger.warning(
                            "Voice download failed: conversation=%d", conversation_id
                        )
                    else:
                        try:
                            result = await transcribe_audio(
                                media.path, _settings.groq_api_key
                            )
                        finally:
                            media.path.unlink(missing_ok=True)
                        if result.success and result.text:
                            ctx.message_content = f"[Voice transcription]: {result.text}"
                            logger.info(
                                "Voice transcribed: conversation=%d, len=%d",
                                conversation_id,
                                len(result.text),
                            )
                        else:
                            logger.warning(
                                "Voice transcription failed: conversation=%d, error=%s",
                                conversation_id,
                                result.error,
                            )
                            # Transcription failed — ask customer to type
                            await client.send_message(
                                conversation_id,
                                "I received your voice message but couldn't understand "
                                "it clearly. Could you type out your query? I'm here to help!",
                            )
                            return
                except Exception:
                    logger.exception("Voice transcription failed: conversation=%d", conversation_id)
                break  # only process first audio attachment

        # 3. Noise filter
        # Get minutes_since_resolve from Redis for stray_ack detection
        minutes_since_resolve: float | None = None
        try:
            from src.config.redis import get_redis
            from src.config.settings import get_settings
            _settings = get_settings()
            _redis = await get_redis(_settings.redis_url)
            resolved_ts = await _redis.get(f"resolved:{ctx.conversation_id}")
            if resolved_ts:
                import time
                elapsed_s = time.time() - float(resolved_ts)
                minutes_since_resolve = elapsed_s / 60.0
        except Exception:
            pass  # Redis error -- proceed without stray_ack check

        noise = await detect_noise(ctx, minutes_since_resolve)
        if noise.is_noise:
            logger.info(
                "Noise detected (%s): conversation=%d",
                noise.noise_type,
                ctx.conversation_id,
            )
            # bot_echo: don't resolve (it's a platform artifact, not a real
            # conversation open). Only csat and stray_ack get resolved.
            if noise.noise_type != "bot_echo":
                try:
                    await client.resolve_conversation(ctx.conversation_id)
                    # Set resolved key so stray_ack detection works for
                    # subsequent messages
                    from src.config.redis import get_redis
                    from src.config.settings import get_settings
                    from src.config.constants import REOPEN_WINDOW_MINUTES
                    import time
                    _settings = get_settings()
                    _redis = await get_redis(_settings.redis_url)
                    resolved_key = f"resolved:{ctx.conversation_id}"
                    await _redis.set(
                        resolved_key,
                        str(int(time.time())),
                        ex=REOPEN_WINDOW_MINUTES * 60,
                    )
                except Exception:
                    logger.exception(
                        "Noise filter: failed to resolve conversation=%d",
                        ctx.conversation_id,
                    )
            return

        # 4. Enrich
        await enrich(ctx)

        # 5. Guards
        await evaluate_guards(ctx)
        if not ctx.guards.allowed:
            logger.info(
                "Guard NEVER_INTERRUPT_HUMAN: dropping message for conversation=%d",
                ctx.conversation_id,
            )
            return

        # Check bot message count -- auto-escalate if too many
        if ctx.message_count >= MAX_BOT_MESSAGES_BEFORE_ESCALATION:
            logger.info(
                "Max bot messages (%d) reached: auto-escalating conversation=%d",
                MAX_BOT_MESSAGES_BEFORE_ESCALATION,
                ctx.conversation_id,
            )
            escalation = EscalationService(client)
            await escalation.escalate(ctx)
            return

        # 6. LLM
        await handle_llm(ctx, client)

        # 7. Execute actions
        await execute_actions(ctx, client)

        logger.info(
            "Pipeline complete: conversation=%d, intent=%s",
            ctx.conversation_id,
            ctx.intent or "none",
        )

        # Release conv lock early so rapid-fire second messages aren't dropped
        # after pipeline completes (ported from TS pipeline/index.ts line 295)
        if conv_lock_key:
            try:
                await _redis.delete(conv_lock_key)
            except Exception:
                pass  # best-effort — TTL will clean up

    except Exception:
        conversation_id = ctx.conversation_id if ctx else payload.get(
            "conversation", {}
        ).get("id", 0)

        # Release conv lock on error too
        if conv_lock_key:
            try:
                await _redis.delete(conv_lock_key)
            except Exception:
                pass
        logger.exception(
            "pipeline: unhandled error -- activating emergency fallback "
            "(conversation=%d)",
            conversation_id,
        )

        if conversation_id:
            # Check if already escalated -- avoid duplicate messages
            # (ported from TS emergencyFallback)
            try:
                from src.config.redis import get_redis
                from src.config.settings import get_settings
                _settings = get_settings()
                _redis = await get_redis(_settings.redis_url)
                already = await _redis.get(f"escalated:{conversation_id}")
                if already:
                    logger.info(
                        "pipeline: emergency fallback -- already escalated, "
                        "skipping (conversation=%d)",
                        conversation_id,
                    )
                    return
            except Exception:
                pass  # Redis error -- proceed with fallback

            try:
                await client.send_message(
                    conversation_id, EMERGENCY_MESSAGE
                )
            except Exception:
                logger.exception(
                    "pipeline: emergency fallback sendMessage failed "
                    "(conversation=%d)",
                    conversation_id,
                )

            try:
                escalation = EscalationService(client)
                await escalation.force_escalate(conversation_id)
            except Exception:
                logger.exception(
                    "pipeline: emergency fallback escalate failed "
                    "(conversation=%d)",
                    conversation_id,
                )
