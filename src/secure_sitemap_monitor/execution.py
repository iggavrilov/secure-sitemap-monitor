"""Shared sequential target execution used by CLI and optional adapters."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from time import monotonic

from secure_sitemap_monitor.http_client import SecureHTTPClient
from secure_sitemap_monitor.models import AppConfig
from secure_sitemap_monitor.monitor import RequestBudget, SitemapMonitor
from secure_sitemap_monitor.reporting.models import RunReport, build_report


def run_targets(
    config: AppConfig,
    target_ids: Sequence[str] | None = None,
    *,
    client: SecureHTTPClient | None = None,
) -> RunReport:
    """Run selected configured targets sequentially with shared run limits."""
    requested = (
        tuple(target_ids)
        if target_ids is not None
        else tuple(target.identifier for target in config.targets)
    )
    if len(requested) != len(set(requested)):
        raise ValueError("duplicate target selection")
    by_id = {target.identifier: target for target in config.targets}
    unknown = next((identifier for identifier in requested if identifier not in by_id), None)
    if unknown is not None:
        raise ValueError("unknown target identifier")
    selected = tuple(target for target in config.targets if target.identifier in set(requested))
    http_client = client or SecureHTTPClient(
        connect_timeout=config.limits.connect_timeout_seconds,
        read_timeout=config.limits.read_timeout_seconds,
        operation_timeout=config.limits.operation_timeout_seconds,
        max_response_bytes=config.limits.max_response_bytes,
        retries=config.limits.retries,
    )
    monitor = SitemapMonitor(config, http_client)
    started_at = datetime.now(UTC)
    deadline = monotonic() + config.limits.operation_timeout_seconds
    shared_budget = RequestBudget(config.limits.max_requests)
    results = tuple(
        monitor.monitor_target(target, shared_request_budget=shared_budget, run_deadline=deadline)
        for target in selected
    )
    return build_report(
        results,
        {target.identifier: target.name for target in selected},
        started_at=started_at,
        run_id=str(uuid.uuid4()),
    )
