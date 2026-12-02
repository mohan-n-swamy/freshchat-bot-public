"""Phone number normalization utilities.

Ported faithfully from freshchat-bot src/utils/phone.ts.

Handles conversion between E.164 (+91XXXXXXXXXX) and 10-digit CRM format.
Validation: Indian mobile numbers must be 10 digits starting with 6-9.
"""

from __future__ import annotations

import re


def normalize_phone(raw: str) -> str | None:
    """Normalize a raw phone string to 10-digit Indian mobile format.

    Ported from TS normalizePhone(): strips +, spaces, dashes, parens,
    strips leading 91, validates 10-digit starting with 6-9.

    Returns:
        10-digit phone string, or None if invalid.
    """
    phone = re.sub(r"[+\s\-()]", "", raw)

    # Strip country code
    if len(phone) == 12 and phone.startswith("91"):
        phone = phone[2:]

    # Validate: 10 digits starting with 6-9
    if re.match(r"^[6-9]\d{9}$", phone):
        return phone

    return None


def to_e164(phone: str) -> str:
    """Normalize a phone number to E.164 format (+91XXXXXXXXXX).

    Handles: +91..., 91..., 0..., bare 10-digit.
    Returns empty string if input is not a valid Indian mobile number.
    """
    if not phone:
        return ""

    # Strip whitespace, dashes, parens
    cleaned = re.sub(r"[\s\-\(\)]+", "", phone)

    # Already E.164
    if re.match(r"^\+91\d{10}$", cleaned):
        return cleaned

    # Has country code without +
    if re.match(r"^91\d{10}$", cleaned):
        return f"+{cleaned}"

    # Leading zero (trunk prefix)
    if re.match(r"^0\d{10}$", cleaned):
        return f"+91{cleaned[1:]}"

    # Bare 10-digit
    if re.match(r"^\d{10}$", cleaned):
        return f"+91{cleaned}"

    return ""


def to_10_digit(phone: str) -> str:
    """Extract 10-digit number from any format. For CRM lookups.

    Returns empty string if extraction fails.
    """
    e164 = to_e164(phone)
    if e164 and len(e164) == 13:  # +91 + 10 digits
        return e164[3:]
    return ""


def mask_phone(phone: str | None) -> str:
    """Mask a phone number for logging — keep last 4 digits only.

    DPDP (India) PII minimization: raw phone numbers must not land in
    application logs. "9876543210" -> "******3210".
    """
    if not phone:
        return "unknown"
    if len(phone) <= 4:
        return "*" * len(phone)
    return "*" * (len(phone) - 4) + phone[-4:]


def is_valid_indian_mobile(phone: str) -> bool:
    """Check if the number is a valid 10-digit Indian mobile number.

    Indian mobile numbers start with 6, 7, 8, or 9.
    Ported from TS: ^[6-9][0-9]{9}$.test(phone)
    """
    ten = to_10_digit(phone)
    return bool(ten and ten[0] in "6789")
