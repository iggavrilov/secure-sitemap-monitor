"""Offline Slack v0 signature verification tests."""

from __future__ import annotations

import hashlib
import hmac

import pytest

from secure_sitemap_monitor.slack.auth import AuthenticationError, verify_request

SECRET = "synthetic-signing-secret"
BODY = b"team_id=TEXAMPLE01&user_id=UEXAMPLE01&text=all"
NOW = 1_700_000_000


def _signature(body: bytes = BODY, timestamp: int = NOW, secret: str = SECRET) -> str:
    base = b"v0:" + str(timestamp).encode() + b":" + body
    digest = hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()
    return f"v0={digest}"


def test_valid_signature_and_fingerprint_do_not_expose_body() -> None:
    verified = verify_request(BODY, str(NOW), _signature(), SECRET, now=NOW)
    assert verified.timestamp == NOW
    assert BODY.decode() not in repr(verified)
    assert SECRET not in repr(verified)


@pytest.mark.parametrize(
    ("timestamp", "signature"),
    [
        (None, "v0=" + "a" * 64),
        ("x", "v0=" + "a" * 64),
        ("1" * 13, "v0=" + "a" * 64),
        (str(NOW), None),
        (str(NOW), "bad"),
        (str(NOW), "v0=" + "A" * 64),
    ],
)
def test_missing_or_malformed_headers_rejected(timestamp, signature) -> None:
    with pytest.raises(AuthenticationError):
        verify_request(BODY, timestamp, signature, SECRET, now=NOW)


@pytest.mark.parametrize("delta", [-301, 301])
def test_stale_or_future_timestamp_rejected(delta: int) -> None:
    stamp = NOW + delta
    with pytest.raises(AuthenticationError, match="outside accepted"):
        verify_request(BODY, str(stamp), _signature(timestamp=stamp), SECRET, now=NOW)


@pytest.mark.parametrize("delta", [-300, 300])
def test_timestamp_window_boundaries_are_inclusive(delta: int) -> None:
    stamp = NOW + delta
    assert (
        verify_request(BODY, str(stamp), _signature(timestamp=stamp), SECRET, now=NOW).timestamp
        == stamp
    )


def test_body_and_secret_changes_invalidate_signature() -> None:
    with pytest.raises(AuthenticationError, match="signature mismatch"):
        verify_request(BODY + b"&text=changed", str(NOW), _signature(), SECRET, now=NOW)
    with pytest.raises(AuthenticationError, match="signature mismatch"):
        verify_request(BODY, str(NOW), _signature(), "different-signing-secret", now=NOW)


def test_missing_secret_fails_closed() -> None:
    with pytest.raises(AuthenticationError, match="unavailable"):
        verify_request(BODY, str(NOW), _signature(), "", now=NOW)
