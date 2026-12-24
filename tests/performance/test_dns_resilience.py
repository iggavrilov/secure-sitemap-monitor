"""Deterministic four-slot resolver saturation, fail-closed behavior and recovery."""

from __future__ import annotations

import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
import trustme

import secure_sitemap_monitor.execution as execution
import secure_sitemap_monitor.http_client as http_client
import secure_sitemap_monitor.monitor as monitoring
from secure_sitemap_monitor.errors import ErrorCategory, TransportError
from secure_sitemap_monitor.http_client import SecureHTTPClient, _resolve_addresses_bounded
from secure_sitemap_monitor.models import AppConfig, Limits, SlackSettings, Target
from secure_sitemap_monitor.slack.delivery import DeliveryCode
from tests.e2e.conftest import urlset
from tests.integration.conftest import (
    TEST_HOST,
    answer_for,
    install_local_transport,
    make_server_context,
)
from tests.integration.https_server import ResponsePlan
from tests.integration.slack_server import LocalCallbackHTTPS
from tests.integration.test_slack_callback_tls import _delivery

pytestmark = pytest.mark.performance


def _answer(address: str) -> list[tuple[int, int, int, str, tuple[str, int]]]:
    return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (address, 443))]


def _resolver_worker_count() -> int:
    return sum(thread.name == "sitemap-dns-resolver" for thread in threading.enumerate())


def _wait_worker_count(expected: int, timeout: float = 1.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _resolver_worker_count() == expected:
            return True
        time.sleep(0.005)
    return _resolver_worker_count() == expected


def test_four_worker_saturation_fails_closed_then_restores_monitor_and_callback(
    monkeypatch,
    tls_authority,
    https_server_factory,
    socket_ledger,
    record_measurement,
) -> None:
    monkeypatch.setattr(http_client, "_DNS_RESOLVER_SLOTS", threading.BoundedSemaphore(4))
    release = threading.Event()
    entered = threading.Barrier(4)
    entered_count = 0
    count_lock = threading.Lock()

    def stalled_resolver(_host: str, _port: int, *, type: int):
        nonlocal entered_count
        assert type == socket.SOCK_STREAM
        with count_lock:
            entered_count += 1
        entered.wait(timeout=2)
        release.wait(3)
        return _answer("8.8.8.8")

    def caller() -> tuple[float, str]:
        started = time.perf_counter_ns()
        try:
            _resolve_addresses_bounded("dns-load.test", stalled_resolver, 0.05)
        except TransportError as error:
            return (time.perf_counter_ns() - started) / 1_000_000_000, error.category.value
        raise AssertionError("stalled lookup unexpectedly returned before release")

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [executor.submit(caller) for _ in range(4)]
        outcomes = [future.result(timeout=1) for future in futures]

    assert entered_count == 4
    assert all(category == ErrorCategory.DNS.value for _elapsed, category in outcomes)
    assert all(elapsed <= 0.20 for elapsed, _category in outcomes)
    assert _resolver_worker_count() == 4

    saturation_started = time.perf_counter_ns()
    for _ in range(100):
        with pytest.raises(TransportError) as raised:
            _resolve_addresses_bounded(
                "unrelated.test", lambda *_args, **_kwargs: _answer("1.1.1.1"), 0.05
            )
        assert raised.value.category is ErrorCategory.DNS
    saturated_callers_seconds = (time.perf_counter_ns() - saturation_started) / 1_000_000_000
    assert saturated_callers_seconds < 0.10
    assert _resolver_worker_count() == 4

    release.set()
    assert _wait_worker_count(0, timeout=1)
    fresh = _resolve_addresses_bounded(
        "fresh-answer.test", lambda *_args, **_kwargs: _answer("1.1.1.1"), 0.2
    )
    assert fresh == ("1.1.1.1",)

    server = https_server_factory(make_server_context(tls_authority, (TEST_HOST,)))
    server.set_route(
        "/map.xml",
        ResponsePlan(
            body=urlset(("https://pages.dns.test/recovered", datetime.now(UTC).isoformat()))
        ),
    )
    resolver = answer_for(server)
    install_local_transport(monkeypatch, server, tls_authority, socket_ledger, resolver)
    monkeypatch.setattr(monitoring, "validate_url_syntax", http_client.validate_url_syntax)
    config = AppConfig(
        (
            Target(
                "dns-recovery",
                "Resolver recovery",
                f"https://{TEST_HOST}:{server.port}/map.xml",
                24,
            ),
        ),
        Limits(
            retries=0, operation_timeout_seconds=2, global_concurrency=1, per_host_concurrency=1
        ),
        SlackSettings(),
    )
    monitor_client = SecureHTTPClient(operation_timeout=2, retries=0, resolver=resolver)
    report = execution.run_targets(config, client=monitor_client)
    assert report.targets[0].status.value == "FRESH"
    assert server.request_paths == ["/map.xml"]

    callback_authority = trustme.CA()
    callback_server = LocalCallbackHTTPS(
        make_server_context(callback_authority, ("hooks.slack.com",))
    ).start()
    try:
        callback = _delivery(callback_server, callback_authority)
        result = callback.deliver(
            "https://hooks.slack.com/commands/TEXAMPLE01/12345/recovery",
            {"text": "recovered"},
        )
        assert result.code is DeliveryCode.DELIVERED
        assert len(callback_server.requests) == 1
    finally:
        callback_server.close()

    record_measurement(
        "dns_four_slot_saturation_and_recovery",
        {
            "resolver_workers_at_saturation": 4,
            "additional_calls_rejected": 100,
            "additional_resolver_workers_created": 0,
            "saturated_callers_total_seconds": saturated_callers_seconds,
            "max_initial_caller_seconds": max(elapsed for elapsed, _ in outcomes),
            "workers_after_release": _resolver_worker_count(),
            "fresh_post_release_answer": fresh[0],
            "subsequent_monitor_status": report.targets[0].status.value,
            "subsequent_callback_deliveries": len(callback_server.requests),
        },
    )


@pytest.mark.stress
def test_daemon_resolver_worker_does_not_hold_process_shutdown() -> None:
    source = "\n".join(
        (
            "import threading, sys",
            "from secure_sitemap_monitor.http_client import _resolve_addresses_bounded",
            "started = threading.Event()",
            "def resolver(host, port, *, type):",
            "    started.set()",
            "    threading.Event().wait(30)",
            "    return []",
            "def caller():",
            "    try: _resolve_addresses_bounded('shutdown.test', resolver, 0.01)",
            "    except Exception: pass",
            "threading.Thread(target=caller, daemon=True).start()",
            "if not started.wait(1): sys.exit(2)",
            "sys.exit(0)",
        )
    )
    began = time.perf_counter_ns()
    completed = subprocess.run(
        [sys.executable, "-c", source], capture_output=True, text=True, timeout=2, check=False
    )
    elapsed = (time.perf_counter_ns() - began) / 1_000_000_000
    assert completed.returncode == 0, completed.stderr
    assert elapsed < 2
