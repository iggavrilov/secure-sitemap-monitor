"""Timestamp and target freshness classifications."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from enum import StrEnum

from secure_sitemap_monitor.sitemap import ParsedLastmod


class MonitorStatus(StrEnum):
    FRESH = "FRESH"
    STALE = "STALE"
    MISSING_LASTMOD = "MISSING_LASTMOD"
    INVALID_LASTMOD = "INVALID_LASTMOD"
    FUTURE_LASTMOD = "FUTURE_LASTMOD"
    FETCH_ERROR = "FETCH_ERROR"
    PARSE_ERROR = "PARSE_ERROR"
    LIMIT_EXCEEDED = "LIMIT_EXCEEDED"
    SECURITY_POLICY_FAILURE = "SECURITY_POLICY_FAILURE"


def entry_status(
    lastmod: ParsedLastmod | None,
    diagnostic: str | None,
    *,
    now: datetime,
    threshold: timedelta,
    future_tolerance: timedelta = timedelta(minutes=5),
) -> MonitorStatus:
    if diagnostic:
        return MonitorStatus.INVALID_LASTMOD
    if lastmod is None:
        return MonitorStatus.MISSING_LASTMOD
    if now.tzinfo is None:
        raise ValueError("monitor clock must be timezone-aware")
    normalized_now = now.astimezone(UTC)
    if lastmod.value > normalized_now + future_tolerance:
        return MonitorStatus.FUTURE_LASTMOD
    if normalized_now - lastmod.value <= threshold:
        return MonitorStatus.FRESH
    return MonitorStatus.STALE
