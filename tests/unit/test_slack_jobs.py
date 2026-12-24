"""Fixed worker count, bounded queue, and shutdown tests."""

from __future__ import annotations

import threading

import pytest

from secure_sitemap_monitor.slack.jobs import (
    BoundedJobRunner,
    JobQueueFull,
    JobRunnerClosed,
)


def test_worker_pool_is_fixed_and_queue_capacity_is_enforced() -> None:
    jobs = BoundedJobRunner(workers=1, capacity=1)
    started = threading.Event()
    release = threading.Event()
    finished: list[str] = []

    def blocking() -> None:
        started.set()
        release.wait(2)
        finished.append("first")

    try:
        jobs.submit(blocking)
        assert started.wait(1)
        jobs.submit(lambda: finished.append("second"))
        with pytest.raises(JobQueueFull):
            jobs.submit(lambda: finished.append("third"))
        assert len(jobs._threads) == 1
    finally:
        release.set()
        jobs.shutdown()
    assert finished == ["first", "second"]


def test_worker_exception_is_contained_and_shutdown_closes_runner(caplog) -> None:
    jobs = BoundedJobRunner(workers=1, capacity=2)
    completed = threading.Event()

    def fail() -> None:
        raise RuntimeError("sensitive callback material")

    jobs.submit(fail)
    jobs.submit(completed.set)
    assert completed.wait(1)
    jobs.shutdown()
    jobs.shutdown()
    with pytest.raises(JobRunnerClosed):
        jobs.submit(completed.set)
    assert "sensitive callback material" not in caplog.text
    assert "slack_background_job_failed" in caplog.text


def test_runner_rejects_invalid_bounds() -> None:
    with pytest.raises(ValueError):
        BoundedJobRunner(workers=0, capacity=1)
    with pytest.raises(ValueError):
        BoundedJobRunner(workers=1, capacity=0)
