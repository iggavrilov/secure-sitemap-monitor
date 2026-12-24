"""Generate portfolio screenshots and SVG charts from local verified evidence."""

from __future__ import annotations

import argparse
import html
import json
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from secure_sitemap_monitor.demo import create_demo_report
from secure_sitemap_monitor.reporting.html_report import render_html

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs" / "assets"
INK = "#17364b"
TEAL = "#167b62"
MUTED = "#516575"
PALE = "#e7eef2"


def svg(width: int, height: int, title: str, body: list[str]) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'role="img" aria-label="{html.escape(title, quote=True)}">'
        f"<title>{html.escape(title)}</title>"
        f'<rect width="{width}" height="{height}" rx="12" fill="#f7fafb"/>'
        '<g font-family="Arial, Helvetica, sans-serif">' + "".join(body) + "</g></svg>\n"
    )


def text(x: float, y: float, value: str, size: int = 16, color: str = INK) -> str:
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}">{html.escape(value)}</text>'


def rect(x: float, y: float, w: float, h: float, color: str) -> str:
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="3" fill="{color}"/>'


def collect_count(expression: str) -> int:
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-m", expression],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    matches = re.findall(r"(\d+)(?:/\d+)? tests? collected", result.stdout)
    if not matches:
        raise ValueError("Cannot determine pytest collection count")
    return int(matches[-1])


def inventory_chart() -> str:
    items = [
        (
            "Non-browser regression",
            collect_count("not browser and not performance and not stress and not soak"),
        ),
        ("Browser", collect_count("browser")),
        ("Performance / stress", collect_count("performance or stress")),
        ("Soak", collect_count("soak")),
    ]
    total = sum(n for _, n in items)
    if total != collect_count(""):
        raise ValueError("Test categories do not match unique collection")
    body = [
        text(28, 40, "Unique test inventory", 25),
        text(28, 66, f"{total} cases · non-overlapping selections", 15, MUTED),
    ]
    colors = [TEAL, "#427eaa", "#b77521", "#7654a1"]
    x = 28.0
    for (_, n), color in zip(items, colors, strict=True):
        width = 704 * n / total
        body.append(rect(x, 88, width, 22, color))
        x += width
    for i, ((label, n), color) in enumerate(zip(items, colors, strict=True)):
        y = 145 + i * 31
        body += [rect(28, y - 13, 14, 14, color), text(54, y, label), text(650, y, str(n))]
    return svg(760, 263, "Unique test inventory", body)


def coverage_chart(data: dict[str, Any]) -> str:
    modules = sorted(
        (
            name.replace("\\", "/")
            .split("secure_sitemap_monitor/")[-1]
            .removesuffix(".py")
            .replace("/", "."),
            entry["summary"]["percent_covered"],
        )
        for name, entry in data["files"].items()
    )
    if not modules or any(not 0 <= value <= 100 for _, value in modules):
        raise ValueError("Invalid module coverage")
    rows = (len(modules) + 1) // 2
    body = [
        text(28, 40, "Production module coverage", 25),
        text(
            28,
            66,
            f"Branch-aware combined · {data['totals']['percent_covered']:.2f}% overall",
            15,
            MUTED,
        ),
        text(28, 91, "Gold line marks the 90% minimum. Bars start at zero.", 14, MUTED),
    ]
    for i, (name, value) in enumerate(modules):
        col, row = divmod(i, rows)
        x, y = 28 + col * 425, 122 + row * 40
        body += [
            text(x, y, name, 13),
            rect(x, y + 5, 340, 9, PALE),
            rect(x, y + 5, 340 * value / 100, 9, TEAL if value >= 90 else "#b04444"),
            f'<path d="M{x + 306} {y + 2}v15" stroke="#b77521" stroke-width="2"/>',
            text(x + 347, y + 13, f"{value:.2f}%", 12),
        ]
    return svg(880, 145 + rows * 40, "Branch-aware production module coverage", body)


def performance_chart(data: dict[str, Any]) -> str:
    if data["exit_status"] != 0:
        raise ValueError("Soak profile did not pass")
    m = next(x for x in data["measurements"] if x["name"] == "slack_endpoint_callback_soak")
    body = [
        text(28, 40, "Controlled local soak", 25),
        text(
            28,
            66,
            f"{m['requested_duration_seconds']} seconds · synthetic local workload",
            15,
            MUTED,
        ),
    ]
    for i, (label, key) in enumerate(
        [
            ("Accepted requests", "accepted_requests"),
            ("Completed jobs", "monitor_jobs_completed"),
            ("Local callbacks", "callback_deliveries"),
        ]
    ):
        x = 28 + i * 242
        body += [
            rect(x, 88, 224, 84, PALE),
            text(x + 14, 115, label, 14, MUTED),
            text(x + 14, 152, str(m[key]), 27, TEAL),
        ]
    body += [
        text(28, 210, f"ACK p95 {m['ack_latency_p95_seconds'] * 1000:.2f} ms", 18),
        text(390, 210, f"Queue after drain {m['queue_depth_after_drain']}", 18),
        text(
            28,
            243,
            "Local observation only. Process RSS and handle profiling unavailable.",
            14,
            MUTED,
        ),
    ]
    return svg(760, 267, "Controlled local soak observations", body)


def screenshots() -> None:
    from playwright.sync_api import sync_playwright

    out = ASSETS / "screenshots"
    out.mkdir(parents=True, exist_ok=True)
    scratch = ROOT / "reports" / "portfolio"
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch) as tmp:
        report = Path(tmp) / "demo.html"
        report.write_text(render_html(create_demo_report()), encoding="utf-8")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            for label, width, height in [
                ("desktop", 1440, 900),
                ("tablet", 768, 1024),
                ("mobile", 390, 844),
                ("narrow", 320, 700),
            ]:
                context = browser.new_context(
                    viewport={"width": width, "height": height}, device_scale_factor=1
                )
                context.route("http://**/*", lambda route: route.abort())
                context.route("https://**/*", lambda route: route.abort())
                page = context.new_page()
                page.goto(report.as_uri())
                assert page.get_by_role("heading", name="Sitemap Monitor").is_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert page.evaluate("document.body.scrollWidth <= innerWidth")
                page.screenshot(path=str(out / f"chromium-{label}.png"), animations="disabled")
                context.close()
            browser.close()


def responsive_replay(trace: Path) -> None:
    """Replay the retained synthetic HTML with and without the documented CSS fix."""
    from playwright.sync_api import sync_playwright

    with zipfile.ZipFile(trace) as archive:
        candidates = [name for name in archive.namelist() if name.endswith(".html")]
        if len(candidates) != 1:
            raise ValueError("Expected exactly one HTML snapshot in the trace")
        original = archive.read(candidates[0]).decode("utf-8")
    if "overflow-wrap: anywhere" in original or "Diagnostic-" not in original:
        raise ValueError("Trace does not match the recorded overflow fixture")
    out = ASSETS / "screenshots"
    out.mkdir(parents=True, exist_ok=True)
    scratch = ROOT / "reports" / "portfolio"
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch) as tmp, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for label, content in [
            ("before", original),
            (
                "after",
                original.replace(
                    "</style>", ".diagnostics { overflow-wrap: anywhere; }</style>", 1
                ),
            ),
        ]:
            page = browser.new_page(viewport={"width": 320, "height": 700})
            page.route("http://**/*", lambda route: route.abort())
            page.route("https://**/*", lambda route: route.abort())
            snapshot = Path(tmp) / f"{label}.html"
            snapshot.write_text(content, encoding="utf-8")
            page.goto(snapshot.as_uri())
            width = page.evaluate("document.documentElement.scrollWidth")
            assert width > 320 if label == "before" else width == 320
            page.locator(".diagnostics").evaluate(
                "(el) => window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY)"
            )
            page.screenshot(path=str(out / f"responsive-{label}-replay.png"), animations="disabled")
            print(f"Responsive {label} document width: {width}px")
            page.close()
        browser.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coverage", type=Path, required=True)
    parser.add_argument("--soak", type=Path, required=True)
    parser.add_argument("--screenshots", action="store_true")
    parser.add_argument("--responsive-trace", type=Path)
    args = parser.parse_args()
    charts = ASSETS / "charts"
    charts.mkdir(parents=True, exist_ok=True)
    coverage = json.loads(args.coverage.read_text(encoding="utf-8"))
    soak = json.loads(args.soak.read_text(encoding="utf-8"))
    for name, content in [
        ("test-inventory.svg", inventory_chart()),
        ("module-coverage.svg", coverage_chart(coverage)),
        ("local-soak.svg", performance_chart(soak)),
    ]:
        (charts / name).write_text(content, encoding="utf-8")
    if args.screenshots:
        screenshots()
    if args.responsive_trace:
        responsive_replay(args.responsive_trace)


if __name__ == "__main__":
    main()
