"""LLM provider abstraction with fallback chain.

Primary: Claude Haiku (Anthropic SDK).
Fallback: configurable chain (OpenAI, Google) for resilience.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import anthropic

logger = logging.getLogger(__name__)


@dataclass
class LLMResponse:
    """Standardized response from any LLM provider."""

    content: str
    model: str
    usage: dict[str, int]
    raw: Any = None


class LLMProvider(ABC):
    """Abstract LLM provider interface."""

    @abstractmethod
    async def complete(
        self,
        system: str,
        messages: list[dict[str, str]],
        max_tokens: int = 2048,
        temperature: float = 0.1,
    ) -> LLMResponse:
        """Send a completion request.

        Args:
            system: System prompt.
            messages: Message list (role/content dicts).
            max_tokens: Max response tokens.
            temperature: Sampling temperature.

        Returns:
            Standardized LLMResponse.
        """

    @abstractmethod
    async def close(self) -> None:
        """Release resources."""


class AnthropicProvider(LLMProvider):
    """Claude (Anthropic) provider."""

    def __init__(self, api_key: str, model: str = "claude-haiku-4-5") -> None:
        self._client = anthropic.AsyncAnthropic(api_key=api_key)
        self._model = model

    async def complete(
        self,
        system: str,
        messages: list[dict[str, str]],
        max_tokens: int = 2048,
        temperature: float = 0.1,
    ) -> LLMResponse:
        """Call Claude via the Anthropic SDK."""
        response = await self._client.messages.create(
            model=self._model,
            max_tokens=max_tokens,
            temperature=temperature,
            system=system,
            messages=messages,
        )

        content = ""
        for block in response.content:
            if block.type == "text":
                content += block.text

        return LLMResponse(
            content=content,
            model=response.model,
            usage={
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
            },
            raw=response,
        )

    async def close(self) -> None:
        """Close the Anthropic client."""
        await self._client.close()


class FallbackProvider(LLMProvider):
    """Fallback chain: tries providers in order until one succeeds."""

    def __init__(self, providers: list[LLMProvider]) -> None:
        self._providers = providers

    async def complete(
        self,
        system: str,
        messages: list[dict[str, str]],
        max_tokens: int = 2048,
        temperature: float = 0.1,
    ) -> LLMResponse:
        """Try each provider in order. Raise last error if all fail."""
        last_error: Exception | None = None

        for provider in self._providers:
            try:
                return await provider.complete(
                    system, messages, max_tokens, temperature
                )
            except Exception as e:
                logger.warning(
                    "Provider %s failed: %s. Trying next.",
                    type(provider).__name__,
                    str(e),
                )
                last_error = e

        raise RuntimeError(
            f"All LLM providers failed. Last error: {last_error}"
        )

    async def close(self) -> None:
        """Close all providers."""
        for provider in self._providers:
            try:
                await provider.close()
            except Exception:
                pass


def build_provider_chain(
    anthropic_key: str,
    model: str,
    openai_key: str = "",
    google_key: str = "",
) -> LLMProvider:
    """Build the LLM provider with fallback chain.

    Primary is always Anthropic. Fallbacks added if keys are provided.
    """
    providers: list[LLMProvider] = [AnthropicProvider(anthropic_key, model)]

    # Future: add OpenAI and Google providers when their SDKs are integrated
    # if openai_key:
    #     providers.append(OpenAIProvider(openai_key))
    # if google_key:
    #     providers.append(GoogleProvider(google_key))

    if len(providers) == 1:
        return providers[0]
    return FallbackProvider(providers)
