"""Bounded global, workspace, and user rate-limit tests."""

from __future__ import annotations

import threading

from secure_sitemap_monitor.slack.rate_limit import RateLimiter


def test_user_team_global_limits_and_expiration() -> None:
    limiter = RateLimiter(
        global_limit=3,
        team_limit=2,
        user_limit=1,
        window_seconds=10,
        state_capacity=8,
    )
    assert limiter.allow("T1", "U1", now=0)
    assert not limiter.allow("T1", "U1", now=1)
    assert limiter.allow("T1", "U2", now=2)
    assert not limiter.allow("T1", "U3", now=3)
    assert limiter.allow("T1", "U3", now=10)


def test_global_limit_and_state_capacity_fail_closed() -> None:
    global_limiter = RateLimiter(
        global_limit=1,
        team_limit=5,
        user_limit=5,
        window_seconds=10,
        state_capacity=8,
    )
    assert global_limiter.allow("T1", "U1", now=0)
    assert not global_limiter.allow("T2", "U2", now=1)
    small_limiter = RateLimiter(
        global_limit=5,
        team_limit=5,
        user_limit=5,
        window_seconds=10,
        state_capacity=1,
    )
    assert not small_limiter.allow("T1", "U1", now=0)


def test_concurrent_requests_never_exceed_global_limit() -> None:
    limiter = RateLimiter(
        global_limit=5,
        team_limit=100,
        user_limit=100,
        window_seconds=10,
        state_capacity=64,
    )
    barrier = threading.Barrier(20)
    successes: list[bool] = []
    lock = threading.Lock()

    def check(index: int) -> None:
        barrier.wait()
        accepted = limiter.allow(f"T{index:03d}", f"U{index:03d}", now=1)
        with lock:
            successes.append(accepted)

    threads = [threading.Thread(target=check, args=(index,)) for index in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sum(successes) == 5
