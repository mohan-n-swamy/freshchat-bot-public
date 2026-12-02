"""LLM-based intent recognition.

Calls Claude Haiku with the customer message, conversation history,
and enrichment context. Returns structured JSON with intent, entities,
and confidence.

This is a thin wrapper around the LLM handler -- the actual prompt
construction and provider management live in the llm/ package.
For standalone intent recognition (e.g., in tests or shadow mode),
use this module directly.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

from src.config.settings import get_settings
from src.domain.intents.taxonomy import Intent
from src.domain.llm.prompt_builder import build_system_prompt, build_user_messages
from src.domain.llm.providers import build_provider_chain
from src.models.pipeline_context import PipelineContext

logger = logging.getLogger(__name__)


@dataclass
class RecognitionResult:
    """Result of intent recognition."""

    intent: Intent
    confidence: float
    entities: dict[str, Any] = field(default_factory=dict)
    raw_response: str = ""


INTENT_RECOGNITION_PROMPT = """\
Classify the customer's intent. Respond ONLY with valid JSON:
```json
{
  "intent": "<intent_value>",
  "confidence": <0.0-1.0>,
  "entities": {}
}
```
"""


async def recognize_intent(
    ctx: PipelineContext,
    conversation_messages: list[dict[str, Any]] | None = None,
) -> RecognitionResult:
    """Recognize customer intent using LLM.

    Args:
        ctx: Pipeline context with message content and enrichment data.
        conversation_messages: Recent conversation messages for context.

    Returns:
        RecognitionResult with intent, confidence, and entities.
    """
    settings = get_settings()

    system_prompt = build_system_prompt(ctx) + "\n\n" + INTENT_RECOGNITION_PROMPT
    user_messages = build_user_messages(ctx, conversation_messages)

    provider = build_provider_chain(
        anthropic_key=settings.anthropic_api_key,
        model=settings.llm_model,
    )

    try:
        response = await provider.complete(
            system=system_prompt,
            messages=user_messages,
            max_tokens=256,
            temperature=0.0,
        )

        # Parse response
        text = response.content.strip()
        if text.startswith("```"):
            lines = text.split("\n")
            json_lines = []
            started = False
            for line in lines:
                if line.strip().startswith("```") and not started:
                    started = True
                    continue
                if line.strip() == "```" and started:
                    break
                if started:
                    json_lines.append(line)
            text = "\n".join(json_lines)

        parsed = json.loads(text)
        intent_str = parsed.get("intent", "catch_all")

        try:
            intent = Intent(intent_str)
        except ValueError:
            logger.warning(
                "Unknown intent from LLM: '%s', defaulting to CATCH_ALL",
                intent_str,
            )
            intent = Intent.CATCH_ALL

        return RecognitionResult(
            intent=intent,
            confidence=float(parsed.get("confidence", 0.0)),
            entities=parsed.get("entities", {}),
            raw_response=response.content,
        )

    except Exception:
        logger.exception(
            "Intent recognition failed (conversation=%d)",
            ctx.conversation_id,
        )
        return RecognitionResult(
            intent=Intent.CATCH_ALL,
            confidence=0.0,
        )
    finally:
        await provider.close()
