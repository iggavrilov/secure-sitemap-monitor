"""Plain-text console summary with no ANSI dependency."""

from secure_sitemap_monitor.reporting.models import RunReport


def render_console(report: RunReport, *, quiet: bool = False) -> str:
    summary = report.summary
    if quiet:
        return f"{report.status.value}: {summary.target_count} target(s)\n"
    lines = [
        f"Sitemap Monitor: {report.status.value}",
        f"Run: {report.run_id} | Targets: {summary.target_count} | "
        f"Duration: {report.duration_seconds:.3f}s",
        f"Healthy: {summary.healthy_targets}  Warning: {summary.warning_targets}  "
        f"Failed: {summary.failed_targets}",
        f"Sitemaps: {summary.sitemap_documents}  URLs: {summary.url_entries}  "
        f"Requests: {summary.request_attempts}",
        f"Fresh: {summary.fresh_entries}  Stale: {summary.stale_entries}  "
        f"Missing: {summary.missing_lastmod}  Invalid: {summary.invalid_lastmod}  "
        f"Future: {summary.future_lastmod}  Duplicates: {summary.duplicate_urls}",
    ]
    if report.demonstration:
        lines.insert(1, "SYNTHETIC DEMONSTRATION DATA — no live sites were checked")
    for target in report.targets:
        partial = " [partial]" if target.partial else ""
        lines.append(
            f"- {target.target_id} ({target.display_name}): {target.status.value}{partial}; "
            f"sitemaps={target.sitemap_documents_processed}, URLs={target.url_entries}, "
            f"fresh={target.fresh_entries}, stale={target.stale_entries}, "
            f"missing={target.missing_timestamps}, invalid={target.invalid_timestamps}, "
            f"future={target.future_timestamps}, duplicates={target.duplicate_entries}, "
            f"requests={target.request_attempts}, duration={target.duration_seconds:.3f}s"
        )
        for diagnostic in target.diagnostics:
            lines.append(f"  ! {diagnostic.code}: {diagnostic.message}")
    return "\n".join(lines) + "\n"
