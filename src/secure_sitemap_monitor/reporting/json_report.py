"""Deterministic JSON serialization for completed monitoring runs."""

from __future__ import annotations

import json
import math
from datetime import datetime

from secure_sitemap_monitor.reporting.models import RunReport


def _time(value: datetime | None) -> str | None:
    if value is None:
        return None
    normalized = value.isoformat(timespec="microseconds")
    if normalized.endswith("+00:00"):
        normalized = normalized[:-6] + "Z"
    return normalized


def report_dict(report: RunReport) -> dict[str, object]:
    """Return a schema-versioned JSON-safe mapping with stable field names."""
    targets = []
    for target in report.targets:
        targets.append(
            {
                "target_id": target.target_id,
                "display_name": target.display_name,
                "status": target.status.value,
                "duration_seconds": target.duration_seconds,
                "sitemap_documents_processed": target.sitemap_documents_processed,
                "sitemap_documents_skipped": target.sitemap_documents_skipped,
                "request_attempts": target.request_attempts,
                "url_entries": target.url_entries,
                "valid_timestamps": target.valid_timestamps,
                "missing_timestamps": target.missing_timestamps,
                "invalid_timestamps": target.invalid_timestamps,
                "future_timestamps": target.future_timestamps,
                "fresh_entries": target.fresh_entries,
                "stale_entries": target.stale_entries,
                "duplicate_entries": target.duplicate_entries,
                "newest_lastmod": _time(target.newest_lastmod),
                "oldest_lastmod": _time(target.oldest_lastmod),
                "partial": target.partial,
                "diagnostics": [
                    {"code": item.code, "message": item.message} for item in target.diagnostics
                ],
            }
        )
    summary = report.summary
    return {
        "schema_version": report.schema_version,
        "application_version": report.application_version,
        "run_id": report.run_id,
        "started_at": _time(report.started_at),
        "generated_at": _time(report.generated_at),
        "duration_seconds": report.duration_seconds,
        "status": report.status.value,
        "demonstration": report.demonstration,
        "summary": {
            "target_count": summary.target_count,
            "healthy_targets": summary.healthy_targets,
            "warning_targets": summary.warning_targets,
            "failed_targets": summary.failed_targets,
            "sitemap_documents": summary.sitemap_documents,
            "url_entries": summary.url_entries,
            "fresh_entries": summary.fresh_entries,
            "stale_entries": summary.stale_entries,
            "missing_lastmod": summary.missing_lastmod,
            "invalid_lastmod": summary.invalid_lastmod,
            "future_lastmod": summary.future_lastmod,
            "duplicate_urls": summary.duplicate_urls,
            "request_attempts": summary.request_attempts,
        },
        "targets": targets,
    }


def render_json(report: RunReport) -> str:
    """Serialize strict UTF-8-ready JSON; reject non-finite numbers."""
    payload = json.dumps(
        report_dict(report), ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False
    )
    if not math.isfinite(report.duration_seconds):
        raise ValueError("report duration must be finite")
    return payload + "\n"
