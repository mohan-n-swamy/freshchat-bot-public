"""LLM handler -- build prompt, call LLM, parse response into action plan.

Orchestrates the LLM layer:
  1. Build system prompt with context injection
  2. Build user messages with conversation history
  3. Call LLM provider
  4. Parse JSON response
  5. Validate (no hallucinations, no empty promises, no canned loops)
  6. Convert to action plan on PipelineContext
"""

from __future__ import annotations

import json
import logging
import re
from typing import TYPE_CHECKING, Any

from src.config.settings import get_settings
from src.domain.intents.taxonomy import ESCALATION_ONLY_INTENTS, Intent
from src.domain.llm.prompt_builder import build_system_prompt, build_user_messages
from src.domain.llm.providers import build_provider_chain
from src.domain.llm.validators import validate_llm_response

if TYPE_CHECKING:
    from src.chatwoot_client.client import ChatwootClient

from src.models.pipeline_context import PipelineContext

logger = logging.getLogger(__name__)

FALLBACK_RESPONSE = (
    "I'm not sure I understood that correctly. "
    "Let me connect you to an agent who can help."
)


def _parse_llm_json(raw: str) -> dict[str, Any] | None:
    """Extract and parse JSON from LLM response.

    Ported from TS parseJsonResponse(): attempts in order:
      1. Direct JSON.parse
      2. Extract from markdown code fences (```json...```)
      3. Regex extraction of outer {...} block

    Returns None if nothing works -- caller should handle with escalation fallback.
    """
    text = raw.strip()

    # 1. Direct parse
    try:
        return json.loads(text)
    except (json.JSONDecodeError, ValueError):
        pass

    # 2. Extract from markdown code fences
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if fence_match:
        try:
            return json.loads(fence_match.group(1).strip())
        except (json.JSONDecodeError, ValueError):
            pass

    # 3. Regex fallback -- pull out the outer {...} block
    brace_match = re.search(r"\{[\s\S]*\}", text)
    if brace_match:
        try:
            return json.loads(brace_match.group(0))
        except (json.JSONDecodeError, ValueError):
            pass

    return None


def _build_action_plan(
    parsed: dict[str, Any], ctx: PipelineContext
) -> list[dict[str, Any]]:
    """Convert parsed LLM response into a list of executable actions.

    Handles both formats from the TS bot:
      1. New format: "actions" array with {type, message, privateNote} objects
      2. Legacy format: single "action" + "message" + "privateNote" fields

    Ported from TS normalizeActions().
    """
    intent = parsed.get("intent", "catch_all")

    # New format: actions array
    if isinstance(parsed.get("actions"), list) and len(parsed["actions"]) > 0:
        actions: list[dict[str, Any]] = []
        for a in parsed["actions"]:
            action: dict[str, Any] = {"type": a.get("type", "send_message")}
            # Map "message" key to "content" for executor compatibility
            if a.get("message"):
                action["content"] = a["message"]
            if a.get("privateNote"):
                action["private_note"] = a["privateNote"]
            if a.get("private_note"):
                action["private_note"] = a["private_note"]
            actions.append(action)
        return actions

    # Legacy single-action format
    action_type = parsed.get("action", "reply")
    response_text = parsed.get("response", "") or parsed.get("message", "")

    actions = []
    if action_type in ("reply", "send_message"):
        if response_text:
            actions.append({"type": "send_message", "content": response_text})
    elif action_type == "escalate":
        if response_text:
            actions.append({"type": "send_message", "content": response_text})
        private_note = parsed.get("private_note", "") or parsed.get("privateNote", "")
        actions.append({
            "type": "escalate",
            "reason": parsed.get("escalation_reason", ""),
            "private_note": private_note,
        })
        logger.warning(
            "llm-handler: converted legacy single-action format to actions "
            "array (intent=%s, action=%s)",
            intent,
            action_type,
        )
    elif action_type == "resolve":
        if response_text:
            actions.append({"type": "send_message", "content": response_text})
        actions.append({"type": "resolve"})
    elif action_type == "reply_and_resolve":
        if response_text:
            actions.append({"type": "send_message", "content": response_text})
        actions.append({"type": "resolve"})

    return actions


async def handle_llm(ctx: PipelineContext, client: ChatwootClient) -> None:
    """Run the LLM layer: prompt -> call -> parse -> validate -> action plan.

    Args:
        ctx: Pipeline context (modified in-place with intent and actions).
        client: ChatwootClient (used to fetch conversation history).
    """
    settings = get_settings()

    # Build prompt
    system_prompt = build_system_prompt(ctx)

    # Fetch recent conversation messages for context
    try:
        recent_messages = await client.get_messages(ctx.conversation_id)
    except Exception:
        logger.warning(
            "Failed to fetch conversation history (conversation=%d)",
            ctx.conversation_id,
        )
        recent_messages = []

    user_messages = build_user_messages(ctx, recent_messages)

    # Call LLM
    provider = build_provider_chain(
        anthropic_key=settings.anthropic_api_key,
        model=settings.llm_model,
        openai_key=settings.openai_api_key,
        google_key=settings.google_api_key,
    )

    try:
        llm_response = await provider.complete(
            system=system_prompt,
            messages=user_messages,
        )

        # Parse JSON -- uses 3-stage fallback (direct, code fence, brace extract)
        parsed = _parse_llm_json(llm_response.content)
        if parsed is None:
            logger.error(
                "LLM returned unparseable response (conversation=%d): %s",
                ctx.conversation_id,
                llm_response.content[:200],
            )
            ctx.intent = Intent.CATCH_ALL.value
            ctx.actions = [
                {"type": "send_message", "content": FALLBACK_RESPONSE},
                {
                    "type": "escalate",
                    "reason": "LLM response parse failure",
                    "private_note": (
                        "Auto-escalated: LLM response parse failure\n"
                        f"Raw output: {llm_response.content[:500]}"
                    ),
                },
            ]
            return

        # Store intent and response
        ctx.intent = parsed.get("intent", Intent.CATCH_ALL.value)
        ctx.llm_response = parsed

        # Validate
        # Collect previous bot responses for canned-loop detection
        previous_responses = [
            msg.get("content", "")
            for msg in (recent_messages or [])
            if msg.get("message_type") == 1 and msg.get("content")
        ]

        validation = validate_llm_response(
            parsed.get("response", ""),
            ctx,
            previous_responses,
        )

        if validation.should_escalate:
            logger.warning(
                "LLM validation failed (conversation=%d): %s",
                ctx.conversation_id,
                "; ".join(validation.issues),
            )
            ctx.actions = [
                {
                    "type": "send_message",
                    "content": FALLBACK_RESPONSE,
                },
                {
                    "type": "escalate",
                    "reason": f"LLM validation: {'; '.join(validation.issues)}",
                    "private_note": (
                        f"Validation issues: {'; '.join(validation.issues)}\n"
                        f"Original response: {parsed.get('response', '')}"
                    ),
                },
            ]
            return

        # Check if intent requires mandatory escalation
        try:
            intent_enum = Intent(ctx.intent)
            if intent_enum in ESCALATION_ONLY_INTENTS:
                response_text = parsed.get("response", "")
                ctx.actions = [
                    {
                        "type": "send_message",
                        "content": response_text,
                    },
                    {
                        "type": "escalate",
                        "reason": f"Intent {ctx.intent} requires human agent",
                        "private_note": parsed.get("private_note", ""),
                    },
                ]
                return
        except ValueError:
            pass  # Unknown intent, proceed with LLM's action plan

        # Build action plan from LLM response
        ctx.actions = _build_action_plan(parsed, ctx)

    finally:
        await provider.close()
