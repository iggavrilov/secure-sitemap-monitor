"""Replay cache atomicity, expiry, capacity, and concurrency tests."""

from __future__ import annotations

import threading

import pytest

from secure_sitemap_monitor.slack.replay import ReplayCache, ReplayCacheFull


def test_reserve_duplicate_expiration_and_release() -> None:
    cache = ReplayCache(capacity=2, ttl_seconds=10)
    assert cache.reserve("one", now=1)
    assert not cache.reserve("one", now=2)
    assert cache.reserve("one", now=11)
    cache.release("one")
    assert cache.reserve("one", now=12)


def test_cache_fails_closed_at_capacity_and_reclaims_expired_entries() -> None:
    cache = ReplayCache(capacity=1, ttl_seconds=5)
    assert cache.reserve("one", now=0)
    with pytest.raises(ReplayCacheFull):
        cache.reserve("two", now=1)
    assert cache.reserve("two", now=5)


def test_concurrent_duplicates_are_reserved_exactly_once() -> None:
    cache = ReplayCache(capacity=8, ttl_seconds=30)
    barrier = threading.Barrier(12)
    outcomes: list[bool] = []
    outcomes_lock = threading.Lock()

    def reserve() -> None:
        barrier.wait()
        result = cache.reserve("same-fingerprint", now=100)
        with outcomes_lock:
            outcomes.append(result)

    threads = [threading.Thread(target=reserve) for _ in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert outcomes.count(True) == 1
    assert outcomes.count(False) == 11
