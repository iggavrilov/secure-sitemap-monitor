"""Worker startup and graceful draining integrated with the real endpoint."""

from __future__ import annotations

import threading
import time

import pytest

from secure_sitemap_monitor.slack.jobs import BoundedJobRunner

from .slack_server import LocalSlackHTTP
from .test_slack_concurrency import _app, _config
from .test_slack_http import FIELDS, _body, _headers, _post

pytestmark = [pytest.mark.integration, pytest.mark.security, pytest.mark.network_local]


def test_worker_pool_starts_fixed_size_drains_accepted_jobs_and_closes_endpoint() -> None:
    started, release = threading.Event(), threading.Event()
    completed: list[str] = []

    def monitor(ids):
        if not started.is_set():
            started.set()
            release.wait(2)
        completed.append(ids[0])
        from secure_sitemap_monitor.demo import create_demo_report

        return create_demo_report()

    jobs = BoundedJobRunner(workers=2, capacity=1)
    server = LocalSlackHTTP(
        _app(jobs=jobs, config=_config(worker_count=2, queue_capacity=1), runner=monitor)
    ).start()
    shutdown_done = threading.Event()
    shutdown_thread = threading.Thread(target=lambda: (jobs.shutdown(), shutdown_done.set()))
    try:
        assert len(jobs._threads) == 2 and all(thread.is_alive() for thread in jobs._threads)
        first = _body({**FIELDS, "text": "sample-site"})
        second = _body({**FIELDS, "text": "all"})
        assert "accepted" in str(_post(server.url, first, _headers(first))[1]["text"])
        assert started.wait(1)
        assert "accepted" in str(_post(server.url, second, _headers(second))[1]["text"])

        shutdown_thread.start()
        deadline = time.monotonic() + 1
        while not jobs._closed and time.monotonic() < deadline:
            time.sleep(0.005)
        assert jobs._closed and not shutdown_done.is_set()
        third = _body({**FIELDS, "text": "all"}).replace(b"text=all", b"text=%61ll")
        response = _post(server.url, third, _headers(third))[1]
        assert "busy" in str(response["text"])
        release.set()
        assert shutdown_done.wait(2)
        assert completed == ["sample-site", "sample-site"]
        assert all(not thread.is_alive() for thread in jobs._threads)
    finally:
        release.set()
        server.close()
        if not shutdown_thread.is_alive():
            jobs.shutdown()
        else:
            shutdown_thread.join(timeout=2)
