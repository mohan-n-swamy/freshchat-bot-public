"""Tests for phone normalization and order ID extraction."""

from __future__ import annotations

import pytest

from src.utils.order_id import extract_all_order_ids, extract_order_id
from src.utils.phone import is_valid_indian_mobile, to_10_digit, to_e164


class TestPhoneNormalization:
    """Phone number normalization tests."""

    def test_e164_passthrough(self) -> None:
        """Already E.164 number passes through unchanged."""
        assert to_e164("+919876543210") == "+919876543210"

    def test_country_code_without_plus(self) -> None:
        """91XXXXXXXXXX gets + prepended."""
        assert to_e164("919876543210") == "+919876543210"

    def test_bare_10_digit(self) -> None:
        """10-digit number gets +91 prepended."""
        assert to_e164("9876543210") == "+919876543210"

    def test_leading_zero(self) -> None:
        """Trunk prefix (0) is stripped and +91 prepended."""
        assert to_e164("09876543210") == "+919876543210"

    def test_whitespace_stripped(self) -> None:
        """Spaces in number are stripped."""
        assert to_e164("+91 98765 43210") == "+919876543210"

    def test_dashes_stripped(self) -> None:
        """Dashes in number are stripped."""
        assert to_e164("+91-9876-543-210") == "+919876543210"

    def test_empty_string(self) -> None:
        """Empty string returns empty string."""
        assert to_e164("") == ""

    def test_invalid_short(self) -> None:
        """Too-short number returns empty string."""
        assert to_e164("12345") == ""

    def test_to_10_digit_from_e164(self) -> None:
        """E.164 number extracts 10-digit correctly."""
        assert to_10_digit("+919876543210") == "9876543210"

    def test_to_10_digit_from_bare(self) -> None:
        """Bare 10-digit number returns itself."""
        assert to_10_digit("9876543210") == "9876543210"

    def test_to_10_digit_empty(self) -> None:
        """Invalid input returns empty string."""
        assert to_10_digit("abc") == ""

    def test_valid_indian_mobile(self) -> None:
        """Numbers starting with 6-9 are valid Indian mobiles."""
        assert is_valid_indian_mobile("+919876543210") is True
        assert is_valid_indian_mobile("+916000000000") is True
        assert is_valid_indian_mobile("+917000000000") is True
        assert is_valid_indian_mobile("+918000000000") is True

    def test_invalid_indian_mobile_starts_with_5(self) -> None:
        """Numbers starting with 5 are not valid Indian mobiles."""
        assert is_valid_indian_mobile("+915000000000") is False

    def test_invalid_indian_mobile_empty(self) -> None:
        """Empty string is not valid."""
        assert is_valid_indian_mobile("") is False


class TestOrderIdExtraction:
    """Order ID extraction from message text."""

    def test_blr_order_id(self) -> None:
        """Extract BLR-prefixed order ID."""
        assert extract_order_id("Where is my report for BLR1234567?") == "BLR1234567"

    def test_del_order_id(self) -> None:
        """Extract DEL-prefixed order ID."""
        assert extract_order_id("Order DEL9876543 status") == "DEL9876543"

    def test_mum_order_id(self) -> None:
        """Extract MUM-prefixed order ID."""
        assert extract_order_id("Track MUM4567890") == "MUM4567890"

    @pytest.mark.skip(
        reason="2-letter city prefix (e.g. 'HY') not in TS ORDER_ID_PATTERN; "
        "current regex only matches 3-letter prefixes BLR/HYD/DEL/MUM/NOA/NRL/GGN. "
        "Expanding the prefix set lands in B-3 re-port (R3)."
    )
    def test_short_prefix(self) -> None:
        """2-letter prefix works."""
        assert extract_order_id("Check HY12345") == "HY12345"

    def test_no_order_id(self) -> None:
        """No order ID in text returns None."""
        assert extract_order_id("No order ID here") is None

    def test_empty_string(self) -> None:
        """Empty string returns None."""
        assert extract_order_id("") is None

    def test_none_input(self) -> None:
        """None input returns None."""
        assert extract_order_id(None) is None  # type: ignore[arg-type]

    def test_multiple_order_ids_returns_first(self) -> None:
        """Multiple order IDs -- first one is returned."""
        result = extract_order_id("BLR111111 and DEL222222")
        assert result == "BLR111111"

    def test_extract_all(self) -> None:
        """extract_all_order_ids returns all matches."""
        result = extract_all_order_ids("BLR111111 and DEL222222")
        assert result == ["BLR111111", "DEL222222"]

    def test_extract_all_none(self) -> None:
        """extract_all_order_ids returns empty list when no match."""
        assert extract_all_order_ids("No orders here") == []

    def test_case_insensitive_input(self) -> None:
        """Lowercase input is uppercased before matching."""
        assert extract_order_id("blr1234567") == "BLR1234567"
