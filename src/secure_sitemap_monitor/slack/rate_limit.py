"""Bounded, process-local global/team/user sliding-window limiter."""

from __future__ import annotations

import threading
from collections import deque


class RateLimiter:
    def __init__(
        self,
        *,
        global_limit: int,
        team_limit: int,
        user_limit: int,
        window_seconds: float,
        state_capacity: int,
    ) -> None:
        if min(global_limit, team_limit, user_limit, state_capacity) < 1 or window_seconds <= 0:
            raise ValueError("rate-limit bounds must be positive")
        self.global_limit = global_limit
        self.team_limit = team_limit
        self.user_limit = user_limit
        self.window_seconds = window_seconds
        self.state_capacity = state_capacity
        self._global: deque[float] = deque()
        self._buckets: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, team_id: str, user_id: str, *, now: float) -> bool:
        team_key = f"team:{team_id}"
        user_key = f"user:{team_id}:{user_id}"
        with self._lock:
            self._prune(now)
            team = self._buckets.get(team_key)
            user = self._buckets.get(user_key)
            new_keys = int(team is None) + int(user is None)
            if len(self._buckets) + new_keys > self.state_capacity:
                return False
            if len(self._global) >= self.global_limit:
                return False
            if team is not None and len(team) >= self.team_limit:
                return False
            if user is not None and len(user) >= self.user_limit:
                return False
            self._global.append(now)
            self._buckets.setdefault(team_key, deque()).append(now)
            self._buckets.setdefault(user_key, deque()).append(now)
            return True

    def _prune(self, now: float) -> None:
        boundary = now - self.window_seconds
        while self._global and self._global[0] <= boundary:
            self._global.popleft()
        for key, events in tuple(self._buckets.items()):
            while events and events[0] <= boundary:
                events.popleft()
            if not events:
                del self._buckets[key]
