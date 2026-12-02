"""Tests for HMAC-SHA256 webhook signature verification."""

from __future__ import annotations

import json
import time

import pytest

from src.webhook.hmac_verify import verify_signature
from tests.conftest import compute_hmac


class TestVerifySignature:
    """Unit tests for the verify_signature function."""

    def test_valid_signature(self, hmac_secret: str) -> None:
        """Valid HMAC signature passes verification."""
        body = b'{"event": "message_created"}'
        timestamp = str(int(time.time()))
        signature = compute_hmac(body, timestamp, hmac_secret)

        assert verify_signature(body, timestamp, signature, hmac_secret) is True

    def test_invalid_signature(self, hmac_secret: str) -> None:
        """Wrong signature is rejected."""
        body = b'{"event": "message_created"}'
        timestamp = str(int(time.time()))

        assert verify_signature(body, timestamp, "sha256=bad", hmac_secret) is False

    def test_wrong_secret(self, hmac_secret: str) -> None:
        """Signature computed with different secret is rejected."""
        body = b'{"event": "message_created"}'
        timestamp = str(int(time.time()))
        signature = compute_hmac(body, timestamp, "wrong-secret")

        assert verify_signature(body, timestamp, signature, hmac_secret) is False

    def test_tampered_body(self, hmac_secret: str) -> None:
        """Signature for different body is rejected."""
        original_body = b'{"event": "message_created"}'
        timestamp = str(int(time.time()))
        signature = compute_hmac(original_body, timestamp, hmac_secret)

        tampered_body = b'{"event": "malicious"}'
        assert verify_signature(tampered_body, timestamp, signature, hmac_secret) is False

    def test_tampered_timestamp(self, hmac_secret: str) -> None:
        """Signature with different timestamp is rejected."""
        body = b'{"event": "message_created"}'
        timestamp = str(int(time.time()))
        signature = compute_hmac(body, timestamp, hmac_secret)

        different_timestamp = str(int(time.time()) - 100)
        assert verify_signature(body, different_timestamp, signature, hmac_secret) is False

    def test_empty_body(self, hmac_secret: str) -> None:
        """Empty body produces a valid HMAC (no crash)."""
        body = b""
        timestamp = str(int(time.time()))
        signature = compute_hmac(body, timestamp, hmac_secret)

        assert verify_signature(body, timestamp, signature, hmac_secret) is True

    def test_missing_sha256_prefix(self, hmac_secret: str) -> None:
        """Signature without sha256= prefix is rejected."""
        body = b'{"event": "message_created"}'
        timestamp = str(int(time.time()))
        # Compute correct digest but strip the prefix
        full_sig = compute_hmac(body, timestamp, hmac_secret)
        bare_digest = full_sig.replace("sha256=", "")

        assert verify_signature(body, timestamp, bare_digest, hmac_secret) is False

    def test_complex_payload(self, hmac_secret: str, sample_message_payload: dict) -> None:
        """Full webhook payload verifies correctly."""
        body = json.dumps(sample_message_payload).encode("utf-8")
        timestamp = str(int(time.time()))
        signature = compute_hmac(body, timestamp, hmac_secret)

        assert verify_signature(body, timestamp, signature, hmac_secret) is True
