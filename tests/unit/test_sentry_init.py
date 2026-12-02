"""Tests for Sentry initialisation in app startup.

Two assertions:
  (a) no crash / no sentry_sdk.init call when SENTRY_DSN is unset.
  (b) sentry_sdk.init called with the correct DSN when SENTRY_DSN is set.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch


def test_sentry_init_noop_when_dsn_unset() -> None:
    """_init_sentry must not call sentry_sdk.init when SENTRY_DSN is absent."""
    with patch.dict("os.environ", {}, clear=False):
        # Remove SENTRY_DSN from env for this test.
        import os
        os.environ.pop("SENTRY_DSN", None)

        with patch("sentry_sdk.init") as mock_init:
            # Re-import to get the fresh function (it reads os.environ at call time).
            from src.webhook.app import _init_sentry
            _init_sentry()

        mock_init.assert_not_called()


def test_sentry_init_called_with_dsn_when_set() -> None:
    """_init_sentry must call sentry_sdk.init with the configured DSN."""
    test_dsn = "https://abc123@o123456.ingest.sentry.io/789"

    with patch.dict("os.environ", {"SENTRY_DSN": test_dsn, "SENTRY_ENVIRONMENT": "staging"}):
        with patch("sentry_sdk.init") as mock_init:
            from src.webhook.app import _init_sentry
            _init_sentry()

        mock_init.assert_called_once()
        call_kwargs = mock_init.call_args.kwargs
        assert call_kwargs["dsn"] == test_dsn
        assert call_kwargs["environment"] == "staging"


def test_sentry_init_disables_default_pii() -> None:
    """_init_sentry must pass send_default_pii=False (patient-facing bot)."""
    test_dsn = "https://abc123@o123456.ingest.sentry.io/789"

    with patch.dict("os.environ", {"SENTRY_DSN": test_dsn}):
        with patch("sentry_sdk.init") as mock_init:
            from src.webhook.app import _init_sentry
            _init_sentry()

        mock_init.assert_called_once()
        call_kwargs = mock_init.call_args.kwargs
        assert call_kwargs["send_default_pii"] is False


def test_sentry_init_noop_when_dsn_empty_string() -> None:
    """_init_sentry must treat empty-string DSN (pydantic-settings default) as absent."""
    with patch.dict("os.environ", {"SENTRY_DSN": ""}):
        with patch("sentry_sdk.init") as mock_init:
            from src.webhook.app import _init_sentry
            _init_sentry()

        mock_init.assert_not_called()
