"""Script-free, standalone and escaped HTML dashboard report."""

# ruff: noqa: E501 - static HTML fragments are kept readable as template markup.

from __future__ import annotations

from datetime import datetime
from html import escape

from secure_sitemap_monitor.reporting.models import RunReport

_CSS = """<style>
:root { color-scheme: light; --ink: #172b3a; --muted: #526575; --line: #d7e0e7;
  --bg: #f3f6f8; --card: #fff; --good: #176b4b; --warn: #8a5100; --bad: #9b3030; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink);
  font: 16px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }
main { max-width: 1180px; margin: 0 auto; padding: 28px 20px; }
.hero { background: #17364b; color: white; padding: 26px; border-radius: 14px; }
.hero p { margin: .3rem 0; color: #e4edf3; }
h1, h2 { line-height: 1.2; } h1 { margin: 0 0 8px; font-size: clamp(1.7rem, 4vw, 2.4rem); }
h2 { margin-top: 30px; }
.badge { display: inline-block; border: 1px solid currentColor; border-radius: 999px;
  padding: 2px 10px; font-weight: 700; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(155px, 1fr));
  gap: 12px; margin-top: 18px; }
.card { background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 14px; }
.label { display: block; color: var(--muted); font-size: .86rem; }
.value { font-size: 1.5rem; font-weight: 750; }
.status-FRESH { color: var(--good); }
.status-STALE, .status-MISSING_LASTMOD, .status-INVALID_LASTMOD, .status-FUTURE_LASTMOD { color: var(--warn); }
.status-FAILED, .status-FETCH_ERROR, .status-PARSE_ERROR, .status-LIMIT_EXCEEDED,
.status-SECURITY_POLICY_FAILURE { color: var(--bad); }
.hero .badge { color: #fff; border-color: #fff; }
.bar { display: flex; overflow: hidden; height: 24px; border-radius: 6px; background: #e5ebef; }
.seg { height: 100%; min-width: 0; }
.fresh { background: #26835f; } .stale { background: #d49331; } .missing { background: #718496; }
.invalid { background: #a85165; } .future { background: #6953a3; }
.legend { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 8px; font-size: .9rem; }
.legend span:before { content: ""; display: inline-block; width: 10px; height: 10px;
  margin-right: 5px; background: var(--swatch); }
.table-wrap { overflow-x: auto; background: white; border: 1px solid var(--line); border-radius: 10px; }
table { width: 100%; border-collapse: collapse; min-width: 820px; }
th, td { text-align: left; padding: 10px 12px; border-bottom: 1px solid var(--line); vertical-align: top; }
th { background: #eaf0f4; } tr:last-child td { border-bottom: 0; }
.diagnostics { padding-left: 20px; overflow-wrap: anywhere; } .muted { color: var(--muted); }
footer { margin-top: 32px; padding-top: 14px; border-top: 1px solid var(--line);
  font-size: .9rem; color: var(--muted); }
@media (max-width: 600px) { main { padding: 14px 10px; } .hero { padding: 20px; }
  .value { font-size: 1.25rem; } }
@media print { body { background: white; } .hero { background: #17364b !important;
  print-color-adjust: exact; } .card, .table-wrap { break-inside: avoid; } main { max-width: none; } }
</style>"""


def render_html(report: RunReport, *, max_diagnostics: int = 100) -> str:
    summary = report.summary
    values = [
        ("Fresh", summary.fresh_entries, "fresh", "#26835f"),
        ("Stale", summary.stale_entries, "stale", "#d49331"),
        ("Missing lastmod", summary.missing_lastmod, "missing", "#718496"),
        ("Invalid lastmod", summary.invalid_lastmod, "invalid", "#a85165"),
        ("Future lastmod", summary.future_lastmod, "future", "#6953a3"),
    ]
    total = sum(value for _, value, _, _ in values)
    segments = "".join(
        f'<div class="seg {css}" role="img" aria-label="{label}: {value}" style="width:{(value / total * 100) if total else 0:.3f}%"></div>'
        for label, value, css, _ in values
        if total and value
    )
    legend = " ".join(
        f'<span style="--swatch:{color}">{escape(label)}: {value}</span>'
        for label, value, _, color in values
    )
    cards = [
        ("Targets", summary.target_count),
        ("Healthy", summary.healthy_targets),
        ("Warnings", summary.warning_targets),
        ("Failed", summary.failed_targets),
        ("Sitemaps", summary.sitemap_documents),
        ("URL entries", summary.url_entries),
        ("Fresh", summary.fresh_entries),
        ("Stale", summary.stale_entries),
        ("Duplicates", summary.duplicate_urls),
        ("HTTP attempts", summary.request_attempts),
    ]
    card_html = "".join(
        f'<div class="card"><span class="label">{escape(label)}</span><span class="value">{value}</span></div>'
        for label, value in cards
    )
    rows = []
    for target in report.targets:
        status = target.status.value
        rows.append(
            "<tr>"
            f'<td><strong>{escape(target.target_id)}</strong><br><span class="muted">{escape(target.display_name)}</span></td>'
            f'<td><span class="badge status-{escape(status)}">{escape(status)}</span>{" <strong>(partial)</strong>" if target.partial else ""}</td>'
            f"<td>{target.sitemap_documents_processed}</td><td>{target.url_entries}</td>"
            f"<td>fresh {target.fresh_entries}<br>stale {target.stale_entries}<br>missing {target.missing_timestamps}<br>invalid {target.invalid_timestamps}<br>future {target.future_timestamps}</td>"
            f"<td>{target.request_attempts}</td><td>{target.duration_seconds:.3f}s</td></tr>"
        )
    diagnostics = [
        (target.target_id, item.code, item.message)
        for target in report.targets
        for item in target.diagnostics
    ]
    shown = diagnostics[:max_diagnostics]
    diagnostic_html = (
        "<p>No diagnostics.</p>"
        if not shown
        else '<ul class="diagnostics">'
        + "".join(
            f"<li><strong>{escape(target_id)} / {escape(code)}</strong>: {escape(message)}</li>"
            for target_id, code, message in shown
        )
        + "</ul>"
    )
    if len(diagnostics) > len(shown):
        diagnostic_html += (
            f'<p class="muted">Showing {len(shown)} of {len(diagnostics)} diagnostics; '
            "remaining entries omitted.</p>"
        )
    demo = (
        '<p class="badge">SYNTHETIC DEMONSTRATION DATA — not live monitoring</p>'
        if report.demonstration
        else ""
    )
    rows_html = "".join(rows) or '<tr><td colspan="7">No targets in this report.</td></tr>'
    footer_demo = (
        " Synthetic demonstration data; no live sites were checked." if report.demonstration else ""
    )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>Sitemap Monitor Report — {escape(report.status.value)}</title>{_CSS}</head><body><main>"
        f'<header class="hero"><h1>Sitemap Monitor</h1>{demo}'
        f"<p>Generated {_time(report.generated_at)} · Version {escape(report.application_version)} "
        f"· Run {escape(report.run_id)}</p>"
        f'<p>Status <span class="badge status-{escape(report.status.value)}">'
        f"{escape(report.status.value)}</span> · Duration {report.duration_seconds:.3f}s "
        f"· Schema {escape(report.schema_version)}</p></header>"
        f'<section aria-labelledby="summary"><h2 id="summary">Executive summary</h2><div class="grid">{card_html}</div></section>'
        f'<section aria-labelledby="freshness"><h2 id="freshness">Freshness distribution</h2><div class="bar" role="group" aria-label="Freshness counts">{segments}</div><div class="legend">{legend}</div></section>'
        '<section aria-labelledby="targets"><h2 id="targets">Target overview</h2>'
        '<div class="table-wrap"><table><thead><tr><th>Target</th><th>Status</th>'
        "<th>Sitemaps</th><th>URLs</th><th>Freshness</th><th>Requests</th><th>Duration</th>"
        f"</tr></thead><tbody>{rows_html}</tbody></table></div></section>"
        f'<section aria-labelledby="diagnostics"><h2 id="diagnostics">Diagnostics</h2>{diagnostic_html}</section>'
        "<footer>Schema 1.0 · Independent project. No official affiliation with any website operator is implied."
        f"{footer_demo}</footer></main></body></html>\n"
    )


def _time(value: datetime) -> str:
    return escape(value.isoformat(timespec="seconds").replace("+00:00", "Z"))
