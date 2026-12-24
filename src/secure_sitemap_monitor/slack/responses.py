"""Bounded, non-mentioning Slack message formatting."""

from __future__ import annotations

import re

from secure_sitemap_monitor.reporting.models import RunReport

MAX_SLACK_TEXT = 3000
MAX_TARGETS = 20
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _plain(value: str, limit: int = 128) -> str:
    cleaned = _CONTROL.sub(" ", value).replace("<", "‹").replace(">", "›")
    cleaned = cleaned.replace("@", "@\u200b").replace("&", "and")
    return cleaned[:limit]


def format_report(report: RunReport) -> dict[str, object]:
    summary = report.summary
    lines = [
        f"Sitemap monitor: {report.status.value}",
        f"Targets: {summary.target_count} | Healthy: {summary.healthy_targets} | "
        f"Warnings: {summary.warning_targets} | Failed: {summary.failed_targets}",
        f"Sitemaps: {summary.sitemap_documents} | URLs: {summary.url_entries} | "
        f"Fresh: {summary.fresh_entries} | Stale: {summary.stale_entries}",
        f"Missing: {summary.missing_lastmod} | Invalid: {summary.invalid_lastmod} | "
        f"Future: {summary.future_lastmod} | "
        f"Duplicates: {summary.duplicate_urls} | Requests: {summary.request_attempts}",
        f"Duration: {report.duration_seconds:.3f}s",
    ]
    target_ids = [target.target_id for target in report.targets]
    shown = target_ids[:MAX_TARGETS]
    if shown:
        lines.append("Targets: " + ", ".join(_plain(identifier, 64) for identifier in shown))
    if len(target_ids) > len(shown):
        lines.append(f"Additional targets omitted: {len(target_ids) - len(shown)}")
    categories = sorted({item.code for target in report.targets for item in target.diagnostics})
    if categories:
        lines.append("Diagnostics: " + ", ".join(_plain(code, 64) for code in categories[:12]))
    partial = sum(target.partial for target in report.targets)
    if partial:
        lines.append(f"Partial target results: {partial}")
    if report.demonstration:
        lines.append("Synthetic demonstration data; no live sites were checked.")
    text = "\n".join(lines)
    return {"response_type": "ephemeral", "mrkdwn": False, "text": text[:MAX_SLACK_TEXT]}


def ephemeral_text(message: str) -> dict[str, object]:
    return {"response_type": "ephemeral", "mrkdwn": False, "text": _plain(message, 500)}
