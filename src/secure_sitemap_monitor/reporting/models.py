"""Stable, serializable report model derived from engine results."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from urllib.parse import urlsplit

from secure_sitemap_monitor import __version__
from secure_sitemap_monitor.freshness import MonitorStatus
from secure_sitemap_monitor.monitor import TargetResult


class RunStatus(StrEnum):
    HEALTHY = "HEALTHY"
    WARNING = "WARNING"
    FAILED = "FAILED"


@dataclass(frozen=True, slots=True)
class ReportDiagnostic:
    code: str
    message: str


@dataclass(frozen=True, slots=True)
class TargetReport:
    target_id: str
    display_name: str
    status: MonitorStatus
    duration_seconds: float
    sitemap_documents_processed: int
    sitemap_documents_skipped: int
    request_attempts: int
    url_entries: int
    valid_timestamps: int
    missing_timestamps: int
    invalid_timestamps: int
    future_timestamps: int
    fresh_entries: int
    stale_entries: int
    duplicate_entries: int
    newest_lastmod: datetime | None
    oldest_lastmod: datetime | None
    partial: bool
    diagnostics: tuple[ReportDiagnostic, ...]


@dataclass(frozen=True, slots=True)
class ReportSummary:
    target_count: int
    healthy_targets: int
    warning_targets: int
    failed_targets: int
    sitemap_documents: int
    url_entries: int
    fresh_entries: int
    stale_entries: int
    missing_lastmod: int
    invalid_lastmod: int
    future_lastmod: int
    duplicate_urls: int
    request_attempts: int


@dataclass(frozen=True, slots=True)
class RunReport:
    schema_version: str
    application_version: str
    run_id: str
    started_at: datetime
    generated_at: datetime
    duration_seconds: float
    status: RunStatus
    demonstration: bool
    targets: tuple[TargetReport, ...]
    summary: ReportSummary


_FAILED = {
    MonitorStatus.FETCH_ERROR,
    MonitorStatus.PARSE_ERROR,
    MonitorStatus.LIMIT_EXCEEDED,
    MonitorStatus.SECURITY_POLICY_FAILURE,
}


def build_report(
    results: tuple[TargetResult, ...],
    display_names: dict[str, str],
    *,
    started_at: datetime,
    run_id: str,
    demonstration: bool = False,
    generated_at: datetime | None = None,
) -> RunReport:
    """Derive stable target and aggregate data without changing engine results."""
    ordered = tuple(sorted(results, key=lambda result: result.target_id))
    targets = tuple(
        TargetReport(
            _redact_text(result.target_id),
            _redact_text(display_names.get(result.target_id, result.target_id)),
            result.status,
            round(result.duration_seconds, 6),
            result.sitemap_documents_processed,
            result.sitemap_documents_skipped,
            result.request_attempts,
            result.url_entries,
            result.valid_timestamps,
            result.missing_timestamps,
            result.invalid_timestamps,
            result.future_timestamps,
            result.fresh_entries,
            result.stale_entries,
            result.duplicate_entries,
            result.newest_lastmod,
            result.oldest_lastmod,
            result.partial,
            tuple(
                ReportDiagnostic(_redact_text(item.code), _redact_text(item.message))
                for item in result.diagnostics
            ),
        )
        for result in ordered
    )
    failed = sum(target.status in _FAILED for target in targets)
    healthy = sum(target.status is MonitorStatus.FRESH for target in targets)
    warnings = len(targets) - failed - healthy
    status = RunStatus.FAILED if failed else (RunStatus.WARNING if warnings else RunStatus.HEALTHY)
    summary = ReportSummary(
        len(targets),
        healthy,
        warnings,
        failed,
        sum(target.sitemap_documents_processed for target in targets),
        sum(target.url_entries for target in targets),
        sum(target.fresh_entries for target in targets),
        sum(target.stale_entries for target in targets),
        sum(target.missing_timestamps for target in targets),
        sum(target.invalid_timestamps for target in targets),
        sum(target.future_timestamps for target in targets),
        sum(target.duplicate_entries for target in targets),
        sum(target.request_attempts for target in targets),
    )
    duration = round(sum(target.duration_seconds for target in targets), 6)
    return RunReport(
        "1.0",
        __version__,
        _redact_text(run_id),
        started_at,
        generated_at or datetime.now(started_at.tzinfo),
        duration,
        status,
        demonstration,
        targets,
        summary,
    )


def _redact_text(value: str) -> str:
    """Remove URL query and fragment data from user-controlled report text."""
    pattern = re.compile(r"https?://[^\s<>]+", re.IGNORECASE)

    def replace(match: re.Match[str]) -> str:
        try:
            parts = urlsplit(match.group(0))
            host = parts.hostname or "[invalid-host]"
            if parts.port:
                host = f"{host}:{parts.port}"
            suffix = "?[redacted]" if parts.query else ""
            return f"{parts.scheme}://{host}{parts.path}{suffix}"
        except ValueError:
            return "[redacted URL]"

    return pattern.sub(replace, value)
