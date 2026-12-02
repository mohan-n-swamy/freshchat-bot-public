"""Media downloader -- download attachments from Chatwoot URLs.

Handles images, audio (voice notes), and documents attached to messages.
Downloads to a temp directory for processing (e.g., STT for voice notes).
"""

from __future__ import annotations

import logging
import tempfile
from dataclasses import dataclass
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 30.0
MAX_DOWNLOAD_SIZE = 25 * 1024 * 1024  # 25 MB


@dataclass
class DownloadedMedia:
    """Result of a media download."""

    path: Path
    content_type: str
    size_bytes: int
    original_url: str


async def download_attachment(
    url: str,
    token: str,
    base_url: str = "",
) -> DownloadedMedia | None:
    """Download a media attachment from Chatwoot.

    Args:
        url: Attachment URL (may be relative or absolute).
        token: Chatwoot API token for authentication.
        base_url: Chatwoot base URL (used if url is relative).

    Returns:
        DownloadedMedia with local file path, or None on failure.
    """
    # Resolve relative URLs
    full_url = url if url.startswith("http") else f"{base_url.rstrip('/')}/{url.lstrip('/')}"

    try:
        async with httpx.AsyncClient(
            timeout=DEFAULT_TIMEOUT,
            headers={"api_access_token": token},
            follow_redirects=True,
        ) as client:
            resp = await client.get(full_url)
            resp.raise_for_status()

            # Check size
            content_length = len(resp.content)
            if content_length > MAX_DOWNLOAD_SIZE:
                logger.warning(
                    "Attachment too large (%d bytes): %s",
                    content_length,
                    full_url,
                )
                return None

            # Determine content type and extension
            content_type = resp.headers.get("content-type", "application/octet-stream")
            ext = _ext_from_content_type(content_type)

            # Write to temp file
            tmp = tempfile.NamedTemporaryFile(
                suffix=ext, delete=False, prefix="cw_media_"
            )
            tmp.write(resp.content)
            tmp.close()

            return DownloadedMedia(
                path=Path(tmp.name),
                content_type=content_type,
                size_bytes=content_length,
                original_url=full_url,
            )

    except httpx.HTTPError:
        logger.exception("Failed to download attachment: %s", full_url)
        return None


def _ext_from_content_type(content_type: str) -> str:
    """Map content type to file extension."""
    mapping = {
        "audio/ogg": ".ogg",
        "audio/mpeg": ".mp3",
        "audio/wav": ".wav",
        "audio/mp4": ".m4a",
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
        "application/pdf": ".pdf",
    }
    # Extract base type (ignore params like charset)
    base = content_type.split(";")[0].strip().lower()
    return mapping.get(base, ".bin")
