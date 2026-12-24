"""Slack v0 request signature and timestamp verification."""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass, field

_SIGNATURE = re.compile(r"^v0=[0-9a-f]{64}$")
_TIMESTAMP = re.compile(r"^[0-9]{1,12}$")


class AuthenticationError(ValueError):
    """Safe, classified authentication failure."""


@dataclass(frozen=True, slots=True)
class VerifiedRequest:
    timestamp: int
    fingerprint: str = field(repr=False)


def verify_request(
    raw_body: bytes,
    timestamp_header: str | None,
    signature_header: str | None,
    signing_secret: str,
    *,
    now: float,
    tolerance_seconds: int = 300,
) -> VerifiedRequest:
    """Verify Slack's raw-body v0 HMAC without retaining the body."""
    if not signing_secret:
        raise AuthenticationError("signing secret unavailable")
    if timestamp_header is None or not _TIMESTAMP.fullmatch(timestamp_header):
        raise AuthenticationError("timestamp missing or malformed")
    if signature_header is None or not _SIGNATURE.fullmatch(signature_header):
        raise AuthenticationError("signature missing or malformed")
    timestamp = int(timestamp_header)
    if abs(now - timestamp) > tolerance_seconds:
        raise AuthenticationError("timestamp outside accepted window")
    base = b"v0:" + timestamp_header.encode("ascii") + b":" + raw_body
    expected = "v0=" + hmac.new(signing_secret.encode("utf-8"), base, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature_header):
        raise AuthenticationError("signature mismatch")
    fingerprint = hmac.new(
        signing_secret.encode("utf-8"), b"replay:v0:" + base, hashlib.sha256
    ).hexdigest()
    return VerifiedRequest(timestamp, fingerprint)
