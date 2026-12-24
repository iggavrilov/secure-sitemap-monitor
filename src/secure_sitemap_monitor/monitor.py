"""Bounded sitemap retrieval, traversal, aggregation and freshness monitoring."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from secure_sitemap_monitor.errors import ErrorCategory, TransportError
from secure_sitemap_monitor.freshness import MonitorStatus, entry_status
from secure_sitemap_monitor.http_client import HTTPResult, SecureHTTPClient
from secure_sitemap_monitor.models import AppConfig, Target
from secure_sitemap_monitor.sitemap import SitemapKind, parse_sitemap
from secure_sitemap_monitor.url_policy import validate_url_syntax

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Diagnostic:
    code: str
    message: str


@dataclass(frozen=True, slots=True)
class TargetResult:
    target_id: str
    started_at: datetime
    duration_seconds: float
    status: MonitorStatus
    sitemap_documents_processed: int
    sitemap_documents_skipped: int
    request_attempts: int
    url_entries: int
    valid_timestamps: int
    missing_timestamps: int
    invalid_timestamps: int
    future_timestamps: int
    fresh_entries: int
    stale_entries: int
    duplicate_entries: int
    newest_lastmod: datetime | None
    oldest_lastmod: datetime | None
    partial: bool
    diagnostics: tuple[Diagnostic, ...]


class RequestBudget:
    """Thread-safe budget consumed by each network attempt, retry and redirect."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self._used = 0
        self._lock = threading.Lock()

    @property
    def used(self) -> int:
        with self._lock:
            return self._used

    def consume(self) -> None:
        with self._lock:
            if self._used >= self.limit:
                raise TransportError(ErrorCategory.DEADLINE, "request budget exceeded")
            self._used += 1


class SitemapMonitor:
    """Monitor configured targets without fetching individual page locations."""

    def __init__(
        self,
        config: AppConfig,
        client: SecureHTTPClient,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        monotonic: Callable[[], float] = time.monotonic,
        max_aggregate_bytes: int | None = None,
        allowed_cross_origins: frozenset[str] = frozenset(),
    ) -> None:
        self.config = config
        self.client = client
        self.clock = clock
        self.monotonic = monotonic
        self.max_aggregate_bytes = max_aggregate_bytes or config.limits.max_response_bytes * 4
        self.allowed_cross_origins = allowed_cross_origins

    def monitor_target(
        self,
        target: Target,
        *,
        shared_request_budget: RequestBudget | None = None,
        run_deadline: float | None = None,
    ) -> TargetResult:
        started_at = self.clock().astimezone(UTC)
        started = self.monotonic()
        deadline = (
            run_deadline
            if run_deadline is not None
            else started + self.config.limits.operation_timeout_seconds
        )
        budget = RequestBudget(self.config.limits.max_requests)

        def consume_request() -> None:
            if shared_request_budget is not None:
                shared_request_budget.consume()
            budget.consume()

        root_origin = _origin(target.sitemap_url)
        diagnostics: list[Diagnostic] = []
        queue: list[tuple[str, int]] = [(target.sitemap_url, 0)]
        visited: set[str] = set()
        documents = skipped = total_bytes = 0
        url_entries = valid = missing = invalid = future = fresh = stale = duplicates = 0
        timestamps: list[datetime] = []
        seen_pages: set[str] = set()
        fatal_status: MonitorStatus | None = None
        semaphores: dict[str, threading.BoundedSemaphore] = {}
        semaphore_lock = threading.Lock()

        while queue:
            if len(visited) >= self.config.limits.max_sitemaps:
                fatal_status = MonitorStatus.LIMIT_EXCEEDED
                diagnostics.append(Diagnostic("sitemap_count_limit", "sitemap count limit reached"))
                break
            batch: list[tuple[str, int]] = []
            while queue and len(batch) < self.config.limits.global_concurrency:
                item = queue.pop(0)
                url, depth = item
                if url in visited:
                    skipped += 1
                    continue
                if self.monotonic() >= deadline:
                    skipped += 1
                    fatal_status = MonitorStatus.LIMIT_EXCEEDED
                    diagnostics.append(
                        Diagnostic("operation_deadline", "monitoring deadline reached")
                    )
                    continue
                if depth > self.config.limits.max_recursion_depth:
                    skipped += 1
                    fatal_status = MonitorStatus.LIMIT_EXCEEDED
                    diagnostics.append(
                        Diagnostic("recursion_depth_limit", "sitemap depth limit reached")
                    )
                    continue
                try:
                    validated = validate_url_syntax(url)
                except TransportError:
                    skipped += 1
                    fatal_status = MonitorStatus.SECURITY_POLICY_FAILURE
                    diagnostics.append(
                        Diagnostic("child_url_policy", "child sitemap URL rejected by policy")
                    )
                    continue
                if _origin(url) != root_origin and _origin(url) not in self.allowed_cross_origins:
                    skipped += 1
                    fatal_status = MonitorStatus.SECURITY_POLICY_FAILURE
                    diagnostics.append(
                        Diagnostic("cross_origin_denied", "cross-origin child sitemap denied")
                    )
                    continue
                visited.add(url)
                batch.append((validated.url, depth))
            if not batch:
                continue

            def fetch(
                item: tuple[str, int],
            ) -> tuple[str, int, HTTPResult | None, TransportError | None]:
                url, depth = item
                host = urlsplit(url).hostname or ""
                with semaphore_lock:
                    semaphore = semaphores.setdefault(
                        host, threading.BoundedSemaphore(self.config.limits.per_host_concurrency)
                    )
                try:
                    with semaphore:
                        response = self.client.get(
                            url,
                            target_id=target.identifier,
                            request_guard=consume_request,
                            deadline=deadline,
                        )
                    return url, depth, response, None
                except TransportError as error:
                    return url, depth, None, error

            with ThreadPoolExecutor(max_workers=self.config.limits.global_concurrency) as executor:
                fetched = list(executor.map(fetch, batch))
            for _url, depth, response, fetch_error in fetched:
                if fetch_error is not None:
                    failure_status = (
                        MonitorStatus.LIMIT_EXCEEDED
                        if fetch_error.category in (ErrorCategory.DEADLINE, ErrorCategory.SIZE)
                        else (
                            MonitorStatus.SECURITY_POLICY_FAILURE
                            if fetch_error.category is ErrorCategory.DESTINATION
                            else MonitorStatus.FETCH_ERROR
                        )
                    )
                    fatal_status = failure_status
                    diagnostics.append(
                        Diagnostic(fetch_error.category.value, "sitemap retrieval failed")
                    )
                    logger.warning(
                        "sitemap_fetch_failed",
                        extra={
                            "target_id": target.identifier,
                            "diagnostic_code": fetch_error.category.value,
                        },
                    )
                    continue
                if response is None:
                    fatal_status = MonitorStatus.FETCH_ERROR
                    diagnostics.append(
                        Diagnostic("empty_transport_result", "transport returned no response")
                    )
                    continue
                total_bytes += len(response.body)
                if total_bytes > self.max_aggregate_bytes:
                    fatal_status = MonitorStatus.LIMIT_EXCEEDED
                    diagnostics.append(
                        Diagnostic("aggregate_bytes_limit", "aggregate processing limit reached")
                    )
                    break
                try:
                    document = parse_sitemap(
                        response.body,
                        max_bytes=self.config.limits.max_response_bytes,
                        max_entries=self.config.limits.max_sitemaps * 10_000,
                    )
                except TransportError as error:
                    fatal_status = (
                        MonitorStatus.PARSE_ERROR
                        if error.category is not ErrorCategory.SIZE
                        else MonitorStatus.LIMIT_EXCEEDED
                    )
                    diagnostics.append(
                        Diagnostic(error.category.value, "sitemap document could not be processed")
                    )
                    continue
                documents += 1
                logger.info(
                    "sitemap_document_processed",
                    extra={"target_id": target.identifier, "document_kind": document.kind.value},
                )
                if document.kind is SitemapKind.INDEX:
                    for child in document.entries:
                        if child.location in visited or any(
                            item[0] == child.location for item in queue
                        ):
                            skipped += 1
                            continue
                        if len(queue) >= self.config.limits.max_sitemaps:
                            skipped += 1
                            fatal_status = MonitorStatus.LIMIT_EXCEEDED
                            diagnostics.append(
                                Diagnostic(
                                    "pending_queue_limit", "pending sitemap queue limit reached"
                                )
                            )
                        else:
                            queue.append((child.location, depth + 1))
                    continue
                now = self.clock()
                for entry in document.entries:
                    url_entries += 1
                    if entry.location in seen_pages:
                        duplicates += 1
                    else:
                        seen_pages.add(entry.location)
                    state = entry_status(
                        entry.lastmod,
                        entry.diagnostic,
                        now=now,
                        threshold=timedelta(hours=target.freshness_hours),
                    )
                    if state is MonitorStatus.MISSING_LASTMOD:
                        missing += 1
                    elif state is MonitorStatus.INVALID_LASTMOD:
                        invalid += 1
                    else:
                        valid += 1
                        assert entry.lastmod is not None
                        timestamps.append(entry.lastmod.value)
                        if state is MonitorStatus.FUTURE_LASTMOD:
                            future += 1
                        elif state is MonitorStatus.FRESH:
                            fresh += 1
                        else:
                            stale += 1

        final_status: MonitorStatus | None = fatal_status
        if final_status is None:
            if not url_entries:
                final_status = MonitorStatus.PARSE_ERROR
                diagnostics.append(Diagnostic("no_url_entries", "no page entries were processed"))
            elif missing:
                final_status = MonitorStatus.MISSING_LASTMOD
                diagnostics.append(
                    Diagnostic("missing_lastmod", "one or more page entries lack lastmod")
                )
            elif invalid:
                final_status = MonitorStatus.INVALID_LASTMOD
                diagnostics.append(
                    Diagnostic("invalid_lastmod", "one or more page entries have invalid lastmod")
                )
            elif future:
                final_status = MonitorStatus.FUTURE_LASTMOD
                diagnostics.append(
                    Diagnostic("future_lastmod", "one or more page entries have future lastmod")
                )
            elif stale:
                final_status = MonitorStatus.STALE
            else:
                final_status = MonitorStatus.FRESH
        return TargetResult(
            target.identifier,
            started_at,
            max(0.0, self.monotonic() - started),
            final_status or MonitorStatus.PARSE_ERROR,
            documents,
            skipped,
            budget.used,
            url_entries,
            valid,
            missing,
            invalid,
            future,
            fresh,
            stale,
            duplicates,
            max(timestamps) if timestamps else None,
            min(timestamps) if timestamps else None,
            bool(diagnostics or missing or invalid or future),
            tuple(diagnostics),
        )


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme.lower()}://{(parts.hostname or '').lower()}:{parts.port or 443}"
