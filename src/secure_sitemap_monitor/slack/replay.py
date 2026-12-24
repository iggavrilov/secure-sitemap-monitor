"""Bounded process-local atomic Slack request replay cache."""

from __future__ import annotations

import threading


class ReplayCacheFull(RuntimeError):
    """Replay cache is full after expired entries were removed."""


class ReplayCache:
    def __init__(self, *, capacity: int, ttl_seconds: float) -> None:
        if capacity < 1 or ttl_seconds <= 0:
            raise ValueError("replay cache bounds must be positive")
        self.capacity = capacity
        self.ttl_seconds = ttl_seconds
        self._entries: dict[str, float] = {}
        self._lock = threading.Lock()

    def reserve(self, fingerprint: str, *, now: float) -> bool:
        """Atomically reserve a request; return False when it was already accepted."""
        with self._lock:
            self._expire(now)
            if fingerprint in self._entries:
                return False
            if len(self._entries) >= self.capacity:
                raise ReplayCacheFull
            self._entries[fingerprint] = now + self.ttl_seconds
            return True

    def release(self, fingerprint: str) -> None:
        with self._lock:
            self._entries.pop(fingerprint, None)

    def _expire(self, now: float) -> None:
        for key, expires_at in tuple(self._entries.items()):
            if expires_at <= now:
                del self._entries[key]
