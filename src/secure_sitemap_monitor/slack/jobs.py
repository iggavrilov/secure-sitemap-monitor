"""Fixed-worker, bounded-queue background runner."""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable

logger = logging.getLogger(__name__)


class _Stop:
    pass


_STOP = _Stop()


class JobQueueFull(RuntimeError):
    """The bounded background queue cannot accept another job."""


class JobRunnerClosed(RuntimeError):
    """The background runner has been shut down."""


class BoundedJobRunner:
    def __init__(self, *, workers: int, capacity: int) -> None:
        if workers < 1 or capacity < 1:
            raise ValueError("worker and queue bounds must be positive")
        self.workers = workers
        self.capacity = capacity
        self._queue: queue.Queue[Callable[[], None] | _Stop] = queue.Queue(capacity)
        self._lock = threading.Lock()
        self._closed = False
        self._threads = tuple(
            threading.Thread(
                target=self._work,
                name=f"sitemap-slack-worker-{index + 1}",
                daemon=True,
            )
            for index in range(workers)
        )
        for thread in self._threads:
            thread.start()

    def submit(self, job: Callable[[], None]) -> None:
        with self._lock:
            if self._closed:
                raise JobRunnerClosed
            try:
                self._queue.put_nowait(job)
            except queue.Full:
                raise JobQueueFull from None

    def shutdown(self, *, wait: bool = True) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        for _ in self._threads:
            self._queue.put(_STOP)
        if wait:
            for thread in self._threads:
                thread.join()

    def _work(self) -> None:
        while True:
            job = self._queue.get()
            try:
                if isinstance(job, _Stop):
                    return
                try:
                    job()
                except Exception:
                    logger.error("slack_background_job_failed")
            finally:
                self._queue.task_done()
