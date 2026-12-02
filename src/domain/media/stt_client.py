"""Groq Whisper speech-to-text client for voice note transcription.

Uses Groq's Whisper API for fast, accurate transcription of
WhatsApp voice notes. Falls back gracefully if Groq is unavailable.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

GROQ_STT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
DEFAULT_TIMEOUT = 30.0


@dataclass
class TranscriptionResult:
    """Result of speech-to-text transcription."""

    text: str
    language: str = ""
    duration_seconds: float = 0.0
    success: bool = True
    error: str = ""


async def transcribe_audio(
    file_path: Path,
    api_key: str,
    model: str = "whisper-large-v3",
    language: str = "en",
) -> TranscriptionResult:
    """Transcribe an audio file using Groq Whisper API.

    Args:
        file_path: Path to the audio file.
        api_key: Groq API key.
        model: Whisper model to use.
        language: Expected language (helps accuracy).

    Returns:
        TranscriptionResult with transcribed text.
    """
    if not api_key:
        return TranscriptionResult(
            text="",
            success=False,
            error="Groq API key not configured",
        )

    if not file_path.exists():
        return TranscriptionResult(
            text="",
            success=False,
            error=f"Audio file not found: {file_path}",
        )

    try:
        async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
            with open(file_path, "rb") as f:
                resp = await client.post(
                    GROQ_STT_URL,
                    headers={"Authorization": f"Bearer {api_key}"},
                    files={"file": (file_path.name, f, "audio/ogg")},
                    data={
                        "model": model,
                        "language": language,
                        "response_format": "json",
                    },
                )

            resp.raise_for_status()
            data = resp.json()

            return TranscriptionResult(
                text=data.get("text", ""),
                language=language,
                duration_seconds=data.get("duration", 0.0),
            )

    except httpx.HTTPStatusError as e:
        logger.error(
            "Groq STT HTTP error: status=%d, file=%s",
            e.response.status_code,
            file_path,
        )
        return TranscriptionResult(
            text="",
            success=False,
            error=f"Groq API error: {e.response.status_code}",
        )
    except httpx.HTTPError:
        logger.exception("Groq STT network error: file=%s", file_path)
        return TranscriptionResult(
            text="",
            success=False,
            error="Network error connecting to Groq",
        )
