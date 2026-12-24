"""Production monitoring runs over controlled local TLS at configured concurrency."""

from __future__ import annotations

import time
from dataclasses import replace
from datetime import UTC, datetime

import pytest

import secure_sitemap_monitor.execution as execution
import secure_sitemap_monitor.http_client as http_client
import secure_sitemap_monitor.monitor as monitoring
from secure_sitemap_monitor.freshness import MonitorStatus
from secure_sitemap_monitor.http_client import SecureHTTPClient
from secure_sitemap_monitor.models import AppConfig, Limits, SlackSettings, Target
from tests.e2e.conftest import sitemap_index, sitemap_url, urlset
from tests.integration.conftest import (
    TEST_HOST,
    answer_for,
    install_local_transport,
    make_server_context,
)
from tests.integration.https_server import ResponsePlan

pytestmark = pytest.mark.performance


def _config(server, *, concurrency: int, request_budget: int = 40, depth: int = 5) -> AppConfig:
    return AppConfig(
        targets=(
            Target(
                "load",
                "Controlled local load",
                f"https://{TEST_HOST}:{server.port}/root.xml",
                24,
            ),
        ),
        limits=Limits(
            connect_timeout_seconds=1,
            read_timeout_seconds=1,
            operation_timeout_seconds=8,
            max_response_bytes=1_000_000,
            max_recursion_depth=depth,
            max_sitemaps=20,
            max_requests=request_budget,
            retries=0,
            global_concurrency=concurrency,
            per_host_concurrency=concurrency,
        ),
        slack=SlackSettings(),
    )


def _install_local(monkeypatch, server, authority, ledger, resolver) -> None:
    install_local_transport(monkeypatch, server, authority, ledger, resolver)
    monkeypatch.setattr(monitoring, "validate_url_syntax", http_client.validate_url_syntax)


def _run_local(config, resolver):
    client = SecureHTTPClient(
        connect_timeout=1,
        read_timeout=1,
        operation_timeout=config.limits.operation_timeout_seconds,
        max_response_bytes=config.limits.max_response_bytes,
        retries=0,
        resolver=resolver,
    )
    return execution.run_targets(config, client=client)


@pytest.mark.parametrize("workers", [1, 2, 4, 8])
def test_actual_https_monitoring_obeys_global_and_per_host_worker_limits(
    workers: int,
    monkeypatch,
    tls_authority,
    https_server_factory,
    socket_ledger,
    record_measurement,
) -> None:
    server = https_server_factory(make_server_context(tls_authority, (TEST_HOST,)))
    children = [sitemap_url(server, f"/child-{index}.xml") for index in range(8)]
    server.set_route("/root.xml", ResponsePlan(body=sitemap_index(*children)))
    page_date = datetime.now(UTC).isoformat()
    for index in range(len(children)):
        server.set_route(
            f"/child-{index}.xml",
            ResponsePlan(
                body=urlset((f"https://pages.scale.test/{index}", page_date)),
                header_delay=0.02,
            ),
        )
    resolver = answer_for(server)
    config = _config(server, concurrency=workers)
    _install_local(monkeypatch, server, tls_authority, socket_ledger, resolver)
    began = time.perf_counter_ns()
    report = _run_local(config, resolver)
    elapsed = (time.perf_counter_ns() - began) / 1_000_000_000
    target = report.targets[0]

    assert report.summary.request_attempts == 9
    assert report.summary.url_entries == 8
    assert target.status.value == "FRESH"
    assert len(server.request_paths) == 9
    assert server.peak_active_handlers <= workers
    if workers > 1:
        assert server.peak_active_handlers == workers
    assert server.active_handlers == 0
    record_measurement(
        f"monitor_concurrency_{workers}",
        {
            "configured_global_workers": workers,
            "configured_per_host_workers": workers,
            "peak_server_handlers": server.peak_active_handlers,
            "request_count": len(server.request_paths),
            "request_attempts": target.request_attempts,
            "url_entries": target.url_entries,
            "duration_seconds": elapsed,
            "requests_per_second": target.request_attempts / elapsed,
            "status": target.status.value,
        },
    )


@pytest.mark.stress
def test_shared_request_budget_stops_actual_https_load_without_false_health(
    monkeypatch,
    tls_authority,
    https_server_factory,
    socket_ledger,
) -> None:
    server = https_server_factory(make_server_context(tls_authority, (TEST_HOST,)))
    children = [sitemap_url(server, f"/budget-{index}.xml") for index in range(12)]
    server.set_route("/root.xml", ResponsePlan(body=sitemap_index(*children)))
    for index in range(len(children)):
        server.set_route(
            f"/budget-{index}.xml",
            ResponsePlan(
                body=urlset(
                    (f"https://pages.scale.test/budget/{index}", datetime.now(UTC).isoformat())
                )
            ),
        )
    resolver = answer_for(server)
    config = _config(server, concurrency=4, request_budget=4)
    _install_local(monkeypatch, server, tls_authority, socket_ledger, resolver)
    report = _run_local(config, resolver)
    target = report.targets[0]

    assert len(server.request_paths) <= 4
    assert target.request_attempts <= 4
    assert target.status is MonitorStatus.LIMIT_EXCEEDED


@pytest.mark.stress
def test_pending_queue_limit_fails_closed_under_index_workload(
    monkeypatch,
    tls_authority,
    https_server_factory,
    socket_ledger,
) -> None:
    server = https_server_factory(make_server_context(tls_authority, (TEST_HOST,)))
    children = [sitemap_url(server, f"/limit-{index}.xml") for index in range(7)]
    server.set_route("/root.xml", ResponsePlan(body=sitemap_index(*children)))
    for index in range(len(children)):
        server.set_route(
            f"/limit-{index}.xml",
            ResponsePlan(
                body=urlset(
                    (f"https://pages.scale.test/limit/{index}", datetime.now(UTC).isoformat())
                )
            ),
        )
    resolver = answer_for(server)
    base = _config(server, concurrency=2)
    queue_limited = replace(base, limits=replace(base.limits, max_sitemaps=3))
    _install_local(monkeypatch, server, tls_authority, socket_ledger, resolver)
    queue_report = _run_local(queue_limited, resolver)
    assert queue_report.targets[0].status is MonitorStatus.LIMIT_EXCEEDED
    assert queue_report.targets[0].sitemap_documents_processed <= 4


@pytest.mark.stress
def test_recursion_depth_limit_rejects_nested_workload(
    monkeypatch,
    tls_authority,
    https_server_factory,
    socket_ledger,
) -> None:
    depth_server = https_server_factory(make_server_context(tls_authority, (TEST_HOST,)))
    nested_child = sitemap_url(depth_server, "/depth-child.xml")
    depth_server.set_route("/root.xml", ResponsePlan(body=sitemap_index(nested_child)))
    depth_server.set_route(
        "/depth-child.xml",
        ResponsePlan(
            body=urlset(("https://pages.scale.test/depth", datetime.now(UTC).isoformat()))
        ),
    )
    depth_resolver = answer_for(depth_server)
    _install_local(monkeypatch, depth_server, tls_authority, socket_ledger, depth_resolver)
    depth_report = _run_local(_config(depth_server, concurrency=1, depth=0), depth_resolver)
    assert depth_report.targets[0].status is MonitorStatus.LIMIT_EXCEEDED
    assert depth_server.request_paths == ["/root.xml"]
