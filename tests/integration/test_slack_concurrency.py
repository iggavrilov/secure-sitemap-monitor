"""Concurrent endpoint replay, rate, queue, and acknowledgment checks."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import pytest

from secure_sitemap_monitor.slack.app import create_app
from secure_sitemap_monitor.slack.config import SlackConfig
from secure_sitemap_monitor.slack.jobs import BoundedJobRunner

from .slack_server import LocalSlackHTTP
from .test_slack_http import FIELDS, NOW, _body, _headers, _monitor_config, _post, _report

pytestmark = [pytest.mark.integration, pytest.mark.security, pytest.mark.network_local]


class _Delivery:
    def __init__(self) -> None:
        self.count = 0

    def deliver(self, _url, _payload):
        self.count += 1
        from secure_sitemap_monitor.slack.delivery import DeliveryCode, DeliveryResult

        return DeliveryResult(True, DeliveryCode.DELIVERED, 200)


def _config(**changes) -> SlackConfig:
    values = dict(
        signing_secret="x" * 32,
        allowed_team_ids=frozenset({"TEXAMPLE01", "TEXAMPLE02"}),
        allowed_user_ids=frozenset({"UEXAMPLE01", "UEXAMPLE02"}),
        allowed_channel_ids=frozenset({"CEXAMPLE01"}),
    )
    values.update(changes)
    return SlackConfig(**values)


def _app(*, jobs, config=None, runner=None, delivery=None):
    return create_app(
        slack_config=config or _config(),
        monitor_config=_monitor_config(),
        monitor_runner=runner or (lambda _ids: _report()),
        delivery=delivery or _Delivery(),
        jobs=jobs,
        clock=lambda: NOW,
    )


def test_barrier_synchronized_identical_requests_enqueue_and_deliver_once() -> None:
    jobs, delivery = BoundedJobRunner(workers=1, capacity=4), _Delivery()
    server = LocalSlackHTTP(_app(jobs=jobs, delivery=delivery)).start()
    count = 16
    barrier = Barrier(count)
    body = _body()

    def send(_index):
        barrier.wait(timeout=3)
        return _post(server.url, body)[1]["text"]

    try:
        assert server.server.request_queue_size >= count
        with ThreadPoolExecutor(max_workers=count) as executor:
            results = list(executor.map(send, range(count)))
        accepted = sum(
            str(message).startswith("Monitoring request accepted") for message in results
        )
        replayed = sum("already accepted" in str(message) for message in results)
        assert accepted == 1 and replayed == count - 1
        jobs._queue.join()
        assert delivery.count == 1
    finally:
        server.close()
        jobs.shutdown()


def test_global_workspace_and_user_limits_apply_to_actual_http_requests() -> None:
    jobs, delivery = BoundedJobRunner(workers=1, capacity=8), _Delivery()
    config = _config(global_rate_limit=3, team_rate_limit=2, user_rate_limit=1)
    server = LocalSlackHTTP(_app(jobs=jobs, config=config, delivery=delivery)).start()
    scenarios = [
        ({**FIELDS, "team_id": "TEXAMPLE01", "user_id": "UEXAMPLE01"}, "accepted"),
        ({**FIELDS, "team_id": "TEXAMPLE01", "user_id": "UEXAMPLE02"}, "accepted"),
        ({**FIELDS, "team_id": "TEXAMPLE01", "user_id": "UEXAMPLE01"}, "Rate limit"),
        ({**FIELDS, "team_id": "TEXAMPLE02", "user_id": "UEXAMPLE01"}, "accepted"),
        ({**FIELDS, "team_id": "TEXAMPLE02", "user_id": "UEXAMPLE02"}, "Rate limit"),
    ]
    try:
        results = []
        for fields, _expected in scenarios:
            raw = _body(fields)
            if len(results) == 2:
                raw = raw.replace(b"text=all", b"text=%61ll")
            results.append(_post(server.url, raw, _headers(raw))[1]["text"])
        assert str(results[0]).startswith("Monitoring request accepted")
        assert str(results[1]).startswith("Monitoring request accepted")
        assert "Rate limit" in str(results[2])
        assert str(results[3]).startswith("Monitoring request accepted")
        assert "Rate limit" in str(results[4])
        jobs._queue.join()
        assert delivery.count == 3
    finally:
        server.close()
        jobs.shutdown()


@pytest.mark.parametrize("scope", ["global", "workspace", "user"])
def test_concurrent_rate_limits_hold_at_the_configured_scope(scope: str) -> None:
    request_count = 12
    teams = frozenset(f"T{index:07d}" for index in range(request_count))
    users = frozenset(f"U{index:07d}" for index in range(request_count))
    channels = frozenset(f"C{index:07d}" for index in range(request_count))
    limits = dict(global_rate_limit=2, team_rate_limit=20, user_rate_limit=20)
    if scope == "workspace":
        limits.update(global_rate_limit=20, team_rate_limit=2)
    elif scope == "user":
        limits.update(global_rate_limit=20, user_rate_limit=2)
    config = _config(
        allowed_team_ids=teams,
        allowed_user_ids=users,
        allowed_channel_ids=channels,
        **limits,
    )
    jobs, delivery = BoundedJobRunner(workers=2, capacity=request_count), _Delivery()
    server = LocalSlackHTTP(_app(jobs=jobs, config=config, delivery=delivery)).start()
    barrier = Barrier(request_count)

    def send(index: int) -> str:
        if scope == "global":
            fields = {
                **FIELDS,
                "team_id": "T0000000",
                "user_id": "U0000000",
                "channel_id": f"C{index:07d}",
            }
        elif scope == "workspace":
            fields = {
                **FIELDS,
                "team_id": "T0000000",
                "user_id": f"U{index:07d}",
                "channel_id": "C0000000",
            }
        else:
            fields = {
                **FIELDS,
                "team_id": "T0000000",
                "user_id": "U0000000",
                "channel_id": f"C{index:07d}",
            }
        raw = _body(fields)
        barrier.wait(timeout=3)
        return str(_post(server.url, raw, _headers(raw))[1]["text"])

    try:
        with ThreadPoolExecutor(max_workers=request_count) as executor:
            results = list(executor.map(send, range(request_count)))
        accepted = sum(value.startswith("Monitoring request accepted") for value in results)
        limited = sum("Rate limit" in value for value in results)
        assert accepted == 2 and limited == request_count - 2
        jobs._queue.join()
        assert delivery.count == accepted
    finally:
        server.close()
        jobs.shutdown()


def test_queue_saturation_acknowledges_fast_and_recovers_after_worker_release() -> None:
    started, release, finished = Event(), Event(), Event()
    calls = 0

    def monitor(_ids):
        nonlocal calls
        calls += 1
        if calls == 1:
            started.set()
            release.wait(2)
        if calls == 2:
            finished.set()
        return _report()

    jobs, delivery = BoundedJobRunner(workers=1, capacity=1), _Delivery()
    server = LocalSlackHTTP(_app(jobs=jobs, runner=monitor, delivery=delivery)).start()
    try:
        timings = []
        bodies = (
            _body({**FIELDS, "text": "all"}),
            _body({**FIELDS, "text": "sample-site"}),
            _body({**FIELDS, "text": "all"}).replace(b"text=all", b"text=%61ll"),
        )
        for index, raw in enumerate(bodies):
            began = time.monotonic()
            result = _post(server.url, raw, _headers(raw))[1]["text"]
            timings.append(time.monotonic() - began)
            if index == 0:
                assert started.wait(1)
                assert "accepted" in str(result)
            elif index == 1:
                assert "accepted" in str(result)
            else:
                assert "busy" in str(result)
        assert max(timings) < 3.0
        assert calls == 1
        release.set()
        jobs._queue.join()
        assert finished.is_set() and calls == 2
        assert delivery.count == 2
    finally:
        release.set()
        server.close()
        jobs.shutdown()


def test_acknowledgment_completes_before_blocked_monitor_finishes(record_property) -> None:
    started, release, finished = Event(), Event(), Event()

    def monitor(_ids):
        started.set()
        release.wait(2)
        finished.set()
        return _report()

    jobs = BoundedJobRunner(workers=1, capacity=1)
    server = LocalSlackHTTP(_app(jobs=jobs, runner=monitor)).start()
    try:
        raw = _body()
        began_ns = time.perf_counter_ns()
        status, payload = _post(server.url, raw)
        elapsed = (time.perf_counter_ns() - began_ns) / 1_000_000_000
        record_property("acknowledgment_seconds", f"{elapsed:.9f}")
        assert status == 200 and "accepted" in str(payload["text"])
        assert elapsed < 3.0
        assert started.wait(1) and not finished.is_set()
    finally:
        release.set()
        server.close()
        jobs.shutdown()
    assert finished.is_set()
