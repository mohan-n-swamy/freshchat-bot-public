"""Tests for phone utilities — normalization and PII log masking."""

from src.utils.phone import (
    is_valid_indian_mobile,
    mask_phone,
    normalize_phone,
    to_10_digit,
    to_e164,
)


class TestMaskPhone:
    """DPDP PII minimization — raw phone numbers must never reach logs."""

    def test_masks_10_digit(self):
        assert mask_phone("9876543210") == "******3210"

    def test_masks_e164(self):
        assert mask_phone("+919876543210") == "*********3210"

    def test_none_is_unknown(self):
        assert mask_phone(None) == "unknown"

    def test_empty_is_unknown(self):
        assert mask_phone("") == "unknown"

    def test_short_string_fully_masked(self):
        assert mask_phone("123") == "***"
        assert mask_phone("1234") == "****"

    def test_last_four_visible(self):
        masked = mask_phone("9876543210")
        assert masked.endswith("3210")
        assert "987654" not in masked


class TestNormalizePhone:
    def test_e164_normalizes(self):
        assert normalize_phone("+919876543210") == "9876543210"

    def test_bare_10_digit(self):
        assert normalize_phone("9876543210") == "9876543210"

    def test_invalid_prefix_rejected(self):
        assert normalize_phone("1234567890") is None


class TestToE164:
    def test_bare_10_digit(self):
        assert to_e164("9876543210") == "+919876543210"

    def test_trunk_zero(self):
        assert to_e164("09876543210") == "+919876543210"

    def test_invalid_returns_empty(self):
        assert to_e164("abc") == ""


class TestTo10Digit:
    def test_e164_strips(self):
        assert to_10_digit("+919876543210") == "9876543210"


class TestIsValidIndianMobile:
    def test_valid(self):
        assert is_valid_indian_mobile("9876543210") is True

    def test_invalid_start_digit(self):
        assert is_valid_indian_mobile("1234567890") is False
