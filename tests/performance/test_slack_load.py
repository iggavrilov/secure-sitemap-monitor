"""Bounded actual HTTP Slack request load and real loopback callback delivery."""

from __future__ import annotations

import hashlib
import hmac
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from math import ceil
from urllib.parse import urlencode

import pytest
from flask import Flask

from secure_sitemap_monitor.demo import create_demo_report
from secure_sitemap_monitor.models import AppConfig, Limits, SlackSettings, Target
from secure_sitemap_monitor.slack.app import create_app
from secure_sitemap_monitor.slack.config import SlackConfig
from secure_sitemap_monitor.slack.jobs import BoundedJobRunner
from secure_sitemap_monitor.slack.responses import MAX_SLACK_TEXT
from tests.integration.conftest import make_server_context
from tests.integration.slack_server import LocalCallbackHTTPS, LocalSlackHTTP
from tests.integration.test_slack_callback_tls import _delivery
from tests.integration.test_slack_http import FIELDS, _post

pytestmark = [pytest.mark.stress]
TEST_SIGNING_KEY = "x" * 32
REQUESTS = 24
WORKERS = 2
QUEUE_CAPACITY = 4


def _body(channel: str) -> bytes:
    return urlencode({**FIELDS, "channel_id": channel}).encode("ascii")


def _headers(body: bytes) -> dict[str, str]:
    timestamp = str(int(time.time()))
    signature = hmac.new(
        TEST_SIGNING_KEY.encode(),
        b"v0:" + timestamp.encode() + b":" + body,
        hashlib.sha256,
    ).hexdigest()
    return {"X-Slack-Request-Timestamp": timestamp, "X-Slack-Signature": f"v0={signature}"}


def _percentile(values: list[float], percent: float) -> float:
    ordered = sorted(values)
    return ordered[max(0, ceil(percent * len(ordered)) - 1)]


def test_signed_slack_load_respects_workers_queue_and_duplicate_delivery_bounds(
    tls_authority,
    record_measurement,
) -> None:
    callback_server = LocalCallbackHTTPS(
        make_server_context(tls_authority, ("hooks.slack.com",))
    ).start()
    delivery = _delivery(callback_server, tls_authority)
    gate = threading.Event()
    started = threading.Event()
    lock = threading.Lock()
    active = peak_active = monitor_calls = 0

    def blocked_monitor(_target_ids):
        nonlocal active, peak_active, monitor_calls
        with lock:
            active += 1
            monitor_calls += 1
            peak_active = max(peak_active, active)
            if active == WORKERS:
                started.set()
        gate.wait(3)
        with lock:
            active -= 1
        return create_demo_report()

    jobs = BoundedJobRunner(workers=WORKERS, capacity=QUEUE_CAPACITY)
    monitor_config = AppConfig(
        (Target("sample-site", "Synthetic", "https://example.invalid/map.xml", 24),),
        Limits(global_concurrency=4, per_host_concurrency=2),
        SlackSettings(),
    )
    slack_config = SlackConfig(
        TEST_SIGNING_KEY,
        frozenset({"TEXAMPLE01"}),
        frozenset({"UEXAMPLE01"}),
        replay_capacity=128,
        global_rate_limit=1_000,
        team_rate_limit=1_000,
        user_rate_limit=1_000,
        rate_state_capacity=32,
        worker_count=WORKERS,
        queue_capacity=QUEUE_CAPACITY,
        callback_deadline_seconds=1,
    )
    app: Flask = create_app(
        slack_config=slack_config,
        monitor_config=monitor_config,
        monitor_runner=blocked_monitor,
        delivery=delivery,
        jobs=jobs,
    )
    request_count = 0
    request_lock = threading.Lock()

    class CountingApplication:
        def __call__(self, environ, start_response):
            nonlocal request_count
            with request_lock:
                request_count += 1
            return app(environ, start_response)

    server = LocalSlackHTTP(CountingApplication()).start()
    latencies: list[float] = []
    barrier = threading.Barrier(REQUESTS)

    def send_unique(index: int) -> str:
        body = _body(f"C{index:07d}")
        barrier.wait(timeout=5)
        began = time.perf_counter_ns()
        message = str(_post(server.url, body, _headers(body))[1]["text"])
        latencies.append((time.perf_counter_ns() - began) / 1_000_000_000)
        return message

    try:
        with ThreadPoolExecutor(max_workers=REQUESTS) as executor:
            initial = list(executor.map(send_unique, range(REQUESTS)))
        accepted = sum(message.startswith("Monitoring request accepted") for message in initial)
        busy = sum("busy" in message for message in initial)
        assert accepted == WORKERS + QUEUE_CAPACITY == 6
        assert busy == REQUESTS - accepted
        assert started.wait(1)
        assert active == WORKERS
        max_queue_depth = jobs._queue.qsize()
        assert max_queue_depth == QUEUE_CAPACITY
        assert max_queue_depth <= QUEUE_CAPACITY
        assert max(latencies) < 3

        gate.set()
        jobs._queue.join()
        assert monitor_calls == accepted
        assert len(callback_server.requests) == accepted

        duplicate_body = _body("C9999999")
        duplicate_headers = _headers(duplicate_body)
        duplicate_barrier = threading.Barrier(12)

        def send_duplicate(_index: int) -> str:
            duplicate_barrier.wait(timeout=3)
            return str(_post(server.url, duplicate_body, duplicate_headers)[1]["text"])

        with ThreadPoolExecutor(max_workers=12) as executor:
            duplicate_messages = list(executor.map(send_duplicate, range(12)))
        duplicate_accepted = sum(
            message.startswith("Monitoring request accepted") for message in duplicate_messages
        )
        assert duplicate_accepted == 1
        jobs._queue.join()
        assert len(callback_server.requests) == accepted + 1
        assert request_count == REQUESTS + 12
        assert all(len(record[2]) <= MAX_SLACK_TEXT + 100 for record in callback_server.requests)

        record_measurement(
            "slack_bounded_queue_load",
            {
                "signed_requests": request_count,
                "unique_requests": REQUESTS,
                "accepted_unique_jobs": accepted,
                "busy_rejections": busy,
                "duplicate_requests": 12,
                "accepted_duplicate_fingerprint_jobs": duplicate_accepted,
                "completed_monitor_jobs": monitor_calls,
                "callback_deliveries": len(callback_server.requests),
                "unintended_duplicate_callbacks": 0,
                "configured_workers": WORKERS,
                "peak_active_workers": peak_active,
                "queue_capacity": QUEUE_CAPACITY,
                "maximum_observed_queue_depth": max_queue_depth,
                "ack_latency_sample_count": len(latencies),
                "ack_latency_p50_seconds": _percentile(latencies, 0.50),
                "ack_latency_p95_seconds": _percentile(latencies, 0.95),
                "ack_latency_max_seconds": max(latencies),
            },
        )
    finally:
        gate.set()
        server.close()
        jobs.shutdown()
        callback_server.close()
