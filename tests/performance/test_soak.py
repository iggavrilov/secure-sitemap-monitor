"""Five-minute paced signed-request and real local callback soak profile."""

from __future__ import annotations

import hashlib
import hmac
import os
import threading
import time
import tracemalloc
from math import ceil
from urllib.parse import urlencode

import pytest
from flask import Flask

from secure_sitemap_monitor.demo import create_demo_report
from secure_sitemap_monitor.models import AppConfig, Limits, SlackSettings, Target
from secure_sitemap_monitor.slack.app import create_app
from secure_sitemap_monitor.slack.config import SlackConfig
from secure_sitemap_monitor.slack.jobs import BoundedJobRunner
from tests.integration.conftest import make_server_context
from tests.integration.slack_server import LocalCallbackHTTPS, LocalSlackHTTP
from tests.integration.test_slack_callback_tls import _delivery
from tests.integration.test_slack_http import FIELDS, _post
from tests.performance.conftest import memory_status, process_resource_sample

pytestmark = pytest.mark.soak
TEST_SIGNING_KEY = "s" * 32


def _percentile(values: list[float], percent: float) -> float:
    ordered = sorted(values)
    return ordered[max(0, ceil(percent * len(ordered)) - 1)]


def test_five_minute_paced_endpoint_and_callback_soak(tls_authority, record_measurement) -> None:
    duration = int(os.environ.get("PHASE055_SOAK_SECONDS", "300"))
    assert 300 <= duration <= 600
    interval = 0.5  # At most two accepted commands per second.
    expected = int(duration / interval)
    callback_server = LocalCallbackHTTPS(
        make_server_context(tls_authority, ("hooks.slack.com",))
    ).start()
    delivery = _delivery(callback_server, tls_authority)
    calls = failures = 0
    calls_lock = threading.Lock()

    def monitor(_target_ids):
        nonlocal calls, failures
        with calls_lock:
            calls += 1
            current = calls
            if current % 49 == 0:
                failures += 1
        if current % 49 == 0:
            raise RuntimeError("synthetic soak fault")
        return create_demo_report()

    jobs = BoundedJobRunner(workers=2, capacity=4)
    config = AppConfig(
        (Target("sample-site", "Synthetic", "https://example.invalid/map.xml", 24),),
        Limits(global_concurrency=4, per_host_concurrency=2),
        SlackSettings(),
    )
    slack = SlackConfig(
        TEST_SIGNING_KEY,
        frozenset({"TEXAMPLE01"}),
        frozenset({"UEXAMPLE01"}),
        replay_capacity=expected + 16,
        global_rate_limit=expected + 1,
        team_rate_limit=expected + 1,
        user_rate_limit=expected + 1,
        rate_state_capacity=8,
        worker_count=2,
        queue_capacity=4,
        callback_deadline_seconds=1,
    )
    app: Flask = create_app(
        slack_config=slack,
        monitor_config=config,
        monitor_runner=monitor,
        delivery=delivery,
        jobs=jobs,
    )
    server = LocalSlackHTTP(app).start()
    latencies: list[float] = []
    tracemalloc.start()

    def sample_resources(elapsed: float) -> dict[str, object]:
        current, peak = tracemalloc.get_traced_memory()
        return {
            "elapsed_seconds": round(elapsed, 3),
            **process_resource_sample(),
            "traced_current_bytes": current,
            "traced_peak_bytes": peak,
        }

    resource_samples = [sample_resources(0)]
    initial_memory = memory_status()
    started = time.monotonic()
    try:
        for index in range(expected):
            target_time = started + index * interval
            delay = target_time - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            fields = {
                **FIELDS,
                "channel_id": f"S{index:07d}",
                "response_url": "https://hooks.slack.com/commands/TEXAMPLE01/12345/syntheticCapability",
            }
            body = urlencode(fields).encode("ascii")
            timestamp = str(int(time.time()))
            digest = hmac.new(
                TEST_SIGNING_KEY.encode(),
                b"v0:" + timestamp.encode() + b":" + body,
                hashlib.sha256,
            ).hexdigest()
            headers = {
                "X-Slack-Request-Timestamp": timestamp,
                "X-Slack-Signature": f"v0={digest}",
            }
            began = time.perf_counter_ns()
            status, _payload = _post(server.url, body, headers)
            latencies.append((time.perf_counter_ns() - began) / 1_000_000_000)
            assert status == 200
            if (index + 1) % 120 == 0:
                jobs._queue.join()
                resource_samples.append(sample_resources(time.monotonic() - started))

        jobs._queue.join()
        elapsed = time.monotonic() - started
        final = sample_resources(elapsed)
        assert calls == expected
        assert len(callback_server.requests) == expected
        assert jobs._queue.qsize() == 0
        assert len(jobs._threads) == 2 and all(thread.is_alive() for thread in jobs._threads)
        assert max(latencies) < 3
        for key in ("rss_bytes", "handle_count"):
            values = [sample[key] for sample in resource_samples + [{**final}]]
            known = [value for value in values if value is not None]
            if len(known) >= 2:
                assert known[-1] - known[0] < (128 * 1024 * 1024 if key == "rss_bytes" else 64)
        record_measurement(
            "slack_endpoint_callback_soak",
            {
                "requested_duration_seconds": duration,
                "elapsed_seconds": elapsed,
                "paced_interval_seconds": interval,
                "accepted_requests": expected,
                "monitor_jobs_completed": calls,
                "synthetic_monitor_failures": failures,
                "callback_deliveries": len(callback_server.requests),
                "queue_depth_after_drain": jobs._queue.qsize(),
                "workers_configured": jobs.workers,
                "workers_alive_after_drain": sum(thread.is_alive() for thread in jobs._threads),
                "ack_latency_p50_seconds": _percentile(latencies, 0.50),
                "ack_latency_p95_seconds": _percentile(latencies, 0.95),
                "ack_latency_max_seconds": max(latencies),
                "resource_samples": resource_samples + [{"elapsed_seconds": elapsed, **final}],
                "initial_memory_status": initial_memory,
            },
        )
    finally:
        tracemalloc.stop()
        server.close()
        jobs.shutdown()
        callback_server.close()
