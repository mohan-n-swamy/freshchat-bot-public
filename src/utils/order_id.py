"""Order ID extraction and normalization from message text.

Ported faithfully from freshchat-bot src/utils/order-id.ts and
src/pipeline/normalizer.ts.

Order ID patterns:
  1. Alphanumeric city-prefixed: BLR12345, HYD98765, OBLR12345 (O-prefix variant)
  2. Numeric-only: 6-8 digits (require 6+ to avoid false positives like
     "15000 rupees" which is 5 digits)

City prefixes: BLR, HYD, DEL, MUM, NOA, NRL, GGN
"""

from __future__ import annotations

import re

# Known city prefixes (from TS CITY_PREFIXES)
CITY_PREFIXES = ["BLR", "HYD", "DEL", "MUM", "NOA", "NRL", "GGN"]

# Order ID pattern from TS normalizer.ts:
#   City-prefixed: 5+ digits. Numeric-only: require 6+ digits.
#   O-prefix variant (OBLR, OHYD, etc.) is also supported.
ORDER_ID_PATTERN = re.compile(
    r"\b(?:O?(?:BLR|HYD|DEL|MUM|NOA|NRL|GGN)\d{5,8}|\d{6,8})\b",
    re.IGNORECASE,
)


def normalize_order_id(raw: str) -> str | None:
    """Normalize an order ID string.

    Ported from TS normalizeOrderId():
    - Strip '#'
    - Uppercase
    - Strip leading 'O' if followed by a city prefix (OBLR -> BLR)

    Returns normalized ID or None if empty.
    """
    oid = raw.replace("#", "").upper().strip()
    if not oid:
        return None

    # Strip O-prefix if followed by a known city prefix
    if oid.startswith("O"):
        after_o = oid[1:]
        for prefix in CITY_PREFIXES:
            if after_o.startswith(prefix):
                oid = after_o
                break

    return oid


def extract_order_id(text: str) -> str | None:
    """Extract the first order ID from message text.

    Uses the pattern from TS normalizer.ts, then normalizes with normalizeOrderId.

    Returns:
        The normalized order ID, or None if no match.
    """
    if not text:
        return None

    match = ORDER_ID_PATTERN.search(text)
    if not match:
        return None

    return normalize_order_id(match.group(0))


def extract_all_order_ids(text: str) -> list[str]:
    """Extract all order IDs from message text.

    Returns:
        List of all normalized order IDs (may be empty).
    """
    if not text:
        return []
    matches = ORDER_ID_PATTERN.findall(text)
    results = []
    for m in matches:
        normalized = normalize_order_id(m)
        if normalized:
            results.append(normalized)
    return results


def generate_city_variants(numeric_id: str) -> list[str]:
    """Generate all city-prefix variants for a numeric-only order ID.

    Ported from TS generateCityVariants().
    """
    return [f"{prefix}{numeric_id}" for prefix in CITY_PREFIXES]
