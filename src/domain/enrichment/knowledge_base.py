"""Static knowledge base -- SOP data, pincode serviceability, test reference.

Loads JSON files from the data/ directory at startup and caches in memory.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Data directory (relative to project root)
DATA_DIR = Path(__file__).resolve().parents[3] / "data"

# Cached data
_occ_locations: list[dict[str, Any]] | None = None
_partner_contacts: list[dict[str, Any]] | None = None
_service_zones: dict[str, Any] | None = None


def _load_json(filename: str) -> Any:
    """Load a JSON file from the data directory."""
    path = DATA_DIR / filename
    if not path.exists():
        logger.warning("Knowledge base file not found: %s", path)
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        logger.exception("Failed to load knowledge base file: %s", path)
        return None


def get_occ_locations() -> list[dict[str, Any]]:
    """Get ServiceHub (Service Hub) locations.

    Returns cached data after first load.
    """
    global _occ_locations
    if _occ_locations is None:
        data = _load_json("occ_locations.json")
        _occ_locations = data if isinstance(data, list) else []
    return _occ_locations


def get_partner_contacts() -> list[dict[str, Any]]:
    """Get partner redirect contacts.

    Returns cached data after first load.
    """
    global _partner_contacts
    if _partner_contacts is None:
        data = _load_json("partner_contacts.json")
        _partner_contacts = data if isinstance(data, list) else []
    return _partner_contacts


def get_service_zones() -> dict[str, Any]:
    """Get GeoJSON serviceability zones.

    Returns cached data after first load.
    """
    global _service_zones
    if _service_zones is None:
        data = _load_json("service_zones.json")
        _service_zones = data if isinstance(data, dict) else {}
    return _service_zones


def find_nearest_occ(city: str) -> list[dict[str, Any]]:
    """Find ServiceHub locations in a given city.

    Args:
        city: City name (case-insensitive).

    Returns:
        List of ServiceHub location dicts in the specified city.
    """
    locations = get_occ_locations()
    city_lower = city.lower().strip()
    return [
        loc
        for loc in locations
        if loc.get("city", "").lower().strip() == city_lower
    ]


def is_partner_contact(phone_10: str) -> dict[str, Any] | None:
    """Check if a phone number belongs to a partner contact.

    Args:
        phone_10: 10-digit phone number.

    Returns:
        Partner contact dict if found, None otherwise.
    """
    contacts = get_partner_contacts()
    for contact in contacts:
        if contact.get("phone") == phone_10:
            return contact
    return None


def clear_cache() -> None:
    """Clear all cached knowledge base data. For testing."""
    global _occ_locations, _partner_contacts, _service_zones
    _occ_locations = None
    _partner_contacts = None
    _service_zones = None
