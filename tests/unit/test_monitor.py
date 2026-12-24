"""Offline traversal, aggregation, budget, and concurrency tests."""

import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from secure_sitemap_monitor.config import parse_config
from secure_sitemap_monitor.errors import ErrorCategory, TransportError
from secure_sitemap_monitor.freshness import MonitorStatus
from secure_sitemap_monitor.http_client import HTTPResult
from secure_sitemap_monitor.monitor import RequestBudget, SitemapMonitor

FIXTURES = Path(__file__).parents[1] / "fixtures"
NOW = datetime(2025, 1, 2, tzinfo=UTC)


def config(**limits):
    return parse_config(
        {
            "targets": [
                {
                    "id": "demo",
                    "name": "Demo",
                    "sitemap_url": "https://example.com/index.xml",
                    "freshness_hours": 24,
                }
            ],
            "limits": limits,
        }
    )


class StubClient:
    def __init__(self, files):
        self.files = files
        self.calls = []

    def get(self, url, *, target_id, request_guard=None, deadline=None):
        self.calls.append(url)
        if request_guard:
            request_guard()
        name = url.rsplit("/", 1)[-1]
        if name not in self.files:
            raise TransportError(ErrorCategory.CONNECT, "failed")
        data = self.files[name]
        return HTTPResult(data, 200, 0.01, "application/xml", target_id, 1)


def body(name):
    return (FIXTURES / name).read_bytes()


def test_monitor_nested_index_and_aggregates_duplicates() -> None:
    nested = b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>https://example.com/pages.xml</loc></sitemap><sitemap><loc>https://example.com/pages.xml</loc></sitemap></sitemapindex>'
    pages = b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://example.com/a</loc><lastmod>2025-01-02</lastmod></url><url><loc>https://example.com/a</loc><lastmod>2024-12-01</lastmod></url></urlset>'
    client = StubClient(
        {"index.xml": body("nested_index.xml"), "nested.xml": nested, "pages.xml": pages}
    )
    result = SitemapMonitor(config(), client, clock=lambda: NOW).monitor_target(config().targets[0])
    assert result.url_entries == 2
    assert result.duplicate_entries == 1
    assert result.fresh_entries == 1 and result.stale_entries == 1
    assert result.status is MonitorStatus.STALE
    assert len(client.calls) == 3


def test_missing_lastmod_prevents_healthy_status() -> None:
    client = StubClient({"index.xml": body("urlset_missing.xml")})
    result = SitemapMonitor(config(), client, clock=lambda: NOW).monitor_target(config().targets[0])
    assert result.status is MonitorStatus.MISSING_LASTMOD
    assert result.missing_timestamps == 1


def test_cycles_repeats_and_same_origin_policy() -> None:
    cycle = b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>https://example.com/index.xml</loc></sitemap></sitemapindex>'
    client = StubClient({"index.xml": cycle})
    result = SitemapMonitor(config(), client).monitor_target(config().targets[0])
    assert len(client.calls) == 1 and result.sitemap_documents_skipped == 1
    cross = b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>https://other.example/map.xml</loc></sitemap></sitemapindex>'
    client = StubClient({"index.xml": cross})
    result = SitemapMonitor(config(), client).monitor_target(config().targets[0])
    assert result.status is MonitorStatus.SECURITY_POLICY_FAILURE
    assert "cross_origin_denied" in {item.code for item in result.diagnostics}


def test_cross_origin_explicit_allowlist_and_unsafe_child() -> None:
    cross = b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>https://other.example/map.xml</loc></sitemap></sitemapindex>'
    client = StubClient({"index.xml": cross, "map.xml": body("urlset_missing.xml")})
    monitor = SitemapMonitor(
        config(), client, allowed_cross_origins=frozenset({"https://other.example:443"})
    )
    result = monitor.monitor_target(config().targets[0])
    assert len(client.calls) == 2 and result.partial
    unsafe = b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>http://127.0.0.1/a</loc></sitemap></sitemapindex>'
    result = SitemapMonitor(config(), StubClient({"index.xml": unsafe})).monitor_target(
        config().targets[0]
    )
    assert result.status is MonitorStatus.SECURITY_POLICY_FAILURE
    assert "child_url_policy" in {item.code for item in result.diagnostics}


def test_depth_sitemap_and_request_limits() -> None:
    limits = {"max_recursion_depth": 0, "max_sitemaps": 10}
    client = StubClient({"index.xml": body("nested_index.xml")})
    result = SitemapMonitor(config(**limits), client).monitor_target(config(**limits).targets[0])
    assert result.status is MonitorStatus.LIMIT_EXCEEDED
    assert "recursion_depth_limit" in {item.code for item in result.diagnostics}
    count_limits = {"max_sitemaps": 1}
    client = StubClient({"index.xml": body("nested_index.xml")})
    count_result = SitemapMonitor(config(**count_limits), client).monitor_target(
        config(**count_limits).targets[0]
    )
    assert "sitemap_count_limit" in {item.code for item in count_result.diagnostics}
    budget = RequestBudget(1)
    budget.consume()
    with pytest.raises(TransportError) as error:
        budget.consume()
    assert error.value.category is ErrorCategory.DEADLINE


def test_request_budget_counts_retry_attempts() -> None:
    class RetryClient:
        def get(self, url, *, target_id, request_guard=None, deadline=None):
            request_guard()
            request_guard()
            return HTTPResult(body("urlset_missing.xml"), 200, 0.0, None, target_id, 2)

    limits = {"max_requests": 1}
    result = SitemapMonitor(config(**limits), RetryClient()).monitor_target(
        config(**limits).targets[0]
    )
    assert result.status is MonitorStatus.LIMIT_EXCEEDED
    assert result.request_attempts == 1


def test_fetch_parse_invalid_future_and_aggregate_failures() -> None:
    cfg = config()
    fetch_result = SitemapMonitor(cfg, StubClient({})).monitor_target(cfg.targets[0])
    assert fetch_result.status is MonitorStatus.FETCH_ERROR
    assert fetch_result.partial
    parse_result = SitemapMonitor(cfg, StubClient({"index.xml": b"<broken"})).monitor_target(
        cfg.targets[0]
    )
    assert parse_result.status is MonitorStatus.PARSE_ERROR
    invalid_xml = body("urlset_bad_lastmod.xml")
    invalid_result = SitemapMonitor(
        cfg, StubClient({"index.xml": invalid_xml}), clock=lambda: NOW
    ).monitor_target(cfg.targets[0])
    assert invalid_result.status is MonitorStatus.INVALID_LASTMOD
    future_xml = b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://example.com/a</loc><lastmod>2030-01-01T00:00:00Z</lastmod></url></urlset>'
    future_result = SitemapMonitor(
        cfg, StubClient({"index.xml": future_xml}), clock=lambda: NOW
    ).monitor_target(cfg.targets[0])
    assert future_result.status is MonitorStatus.FUTURE_LASTMOD
    aggregate_result = SitemapMonitor(
        cfg, StubClient({"index.xml": body("urlset_missing.xml")}), max_aggregate_bytes=1
    ).monitor_target(cfg.targets[0])
    assert aggregate_result.status is MonitorStatus.LIMIT_EXCEEDED


def test_safe_logging_omits_sitemap_urls(caplog) -> None:
    private_url = "https://example.com/index.xml?private=never-log"
    cfg = parse_config({"targets": [{"id": "safe-id", "name": "Safe", "sitemap_url": private_url}]})
    monitor = SitemapMonitor(cfg, StubClient({}), clock=lambda: NOW)
    monitor.monitor_target(cfg.targets[0])
    assert any(getattr(record, "target_id", None) == "safe-id" for record in caplog.records)
    assert private_url not in caplog.text


def test_overall_deadline_stops_pending_work() -> None:
    ticks = iter([0.0, 2.0, 2.0])
    cfg = config(operation_timeout_seconds=1, read_timeout_seconds=0.5, connect_timeout_seconds=0.5)
    client = StubClient({"index.xml": body("nested_index.xml")})
    result = SitemapMonitor(cfg, client, monotonic=lambda: next(ticks)).monitor_target(
        cfg.targets[0]
    )
    assert result.status is MonitorStatus.LIMIT_EXCEEDED
    assert "operation_deadline" in {item.code for item in result.diagnostics}


def test_duplicate_sitemap_reference_skipped() -> None:
    repeated = b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>https://example.com/pages.xml</loc></sitemap><sitemap><loc>https://example.com/pages.xml</loc></sitemap></sitemapindex>'
    client = StubClient({"index.xml": repeated, "pages.xml": body("urlset_missing.xml")})
    result = SitemapMonitor(config(), client).monitor_target(config().targets[0])
    assert result.sitemap_documents_skipped == 1
    assert client.calls.count("https://example.com/pages.xml") == 1


def test_global_and_per_host_concurrency_bounded() -> None:
    index = (
        b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + b"".join(
            f"<sitemap><loc>https://example.com/{i}.xml</loc></sitemap>".encode() for i in range(8)
        )
        + b"</sitemapindex>"
    )

    class ConcurrentClient(StubClient):
        active = 0
        peak = 0
        lock = threading.Lock()

        def get(self, url, **kwargs):
            with self.lock:
                self.active += 1
                self.peak = max(self.peak, self.active)
            time.sleep(0.005)
            try:
                return super().get(url, **kwargs)
            finally:
                with self.lock:
                    self.active -= 1

    files = {"index.xml": index, **{f"{i}.xml": body("urlset_missing.xml") for i in range(8)}}
    cfg = config(global_concurrency=3, per_host_concurrency=2)
    client = ConcurrentClient(files)
    result = SitemapMonitor(cfg, client).monitor_target(cfg.targets[0])
    assert client.peak <= 2
    assert result.sitemap_documents_processed == 9
