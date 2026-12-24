"""Deterministic synthetic run using the real monitoring and reporting pipeline."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

from secure_sitemap_monitor.config import parse_config
from secure_sitemap_monitor.errors import ErrorCategory, TransportError
from secure_sitemap_monitor.http_client import HTTPResult
from secure_sitemap_monitor.monitor import RequestBudget, SitemapMonitor
from secure_sitemap_monitor.reporting.models import RunReport, build_report

DEMO_TIME = datetime(2025, 1, 2, 12, 0, tzinfo=UTC)
_NS = "http://www.sitemaps.org/schemas/sitemap/0.9"


class _DemoTransport:
    def __init__(self) -> None:
        self.documents = {
            "fresh.xml": f'<urlset xmlns="{_NS}"><url><loc>https://example.com/fresh</loc><lastmod>2025-01-02T11:00:00Z</lastmod></url></urlset>'.encode(),
            "stale.xml": f'<urlset xmlns="{_NS}"><url><loc>https://example.org/old</loc><lastmod>2024-12-01</lastmod></url></urlset>'.encode(),
            "missing.xml": f'<urlset xmlns="{_NS}"><url><loc>https://example.net/missing</loc></url></urlset>'.encode(),
            "duplicate.xml": f'<urlset xmlns="{_NS}"><url><loc>https://example.edu/a</loc><lastmod>2025-01-02</lastmod></url><url><loc>https://example.edu/a</loc><lastmod>2025-01-02</lastmod></url></urlset>'.encode(),
        }

    def get(
        self,
        url: str,
        *,
        target_id: str,
        request_guard: Callable[[], None] | None = None,
        deadline: float | None = None,
    ) -> HTTPResult:
        if request_guard:
            request_guard()
        name = url.rsplit("/", 1)[-1]
        if name == "failed.xml":
            raise TransportError(ErrorCategory.CONNECT, "synthetic transport failure")
        if name not in self.documents:
            raise TransportError(ErrorCategory.CONNECT, "synthetic document unavailable")
        return HTTPResult(self.documents[name], 200, 0.01, "application/xml", target_id, 1)


class _DeterministicMonotonic:
    def __init__(self) -> None:
        self.value = 0.0

    def __call__(self) -> float:
        current = self.value
        self.value += 0.001
        return current


def create_demo_report() -> RunReport:
    """Run five synthetic targets through the production monitor and result builder."""
    specs = [
        ("demo-fresh", "Synthetic healthy target", "fresh.xml"),
        ("demo-stale", "Synthetic stale target", "stale.xml"),
        ("demo-missing", "Synthetic missing data target", "missing.xml"),
        ("demo-duplicate", "Synthetic duplicate URL target", "duplicate.xml"),
        ("demo-failure", "Synthetic fetch failure target", "failed.xml"),
    ]
    config = parse_config(
        {
            "targets": [
                {
                    "id": identifier,
                    "name": name,
                    "sitemap_url": f"https://{identifier}.example/{document}",
                    "freshness_hours": 24,
                }
                for identifier, name, document in specs
            ],
            "limits": {"operation_timeout_seconds": 30, "read_timeout_seconds": 5},
        }
    )
    monotonic = _DeterministicMonotonic()
    monitor = SitemapMonitor(
        config,
        _DemoTransport(),  # type: ignore[arg-type]
        clock=lambda: DEMO_TIME,
        monotonic=monotonic,
    )
    shared_budget = RequestBudget(config.limits.max_requests)
    deadline = config.limits.operation_timeout_seconds
    results = tuple(
        monitor.monitor_target(target, shared_request_budget=shared_budget, run_deadline=deadline)
        for target in config.targets
    )
    return build_report(
        results,
        {target.identifier: target.name for target in config.targets},
        started_at=DEMO_TIME,
        generated_at=DEMO_TIME,
        run_id="demo-20250102T120000Z",
        demonstration=True,
    )
