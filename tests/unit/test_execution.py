"""Shared offline monitoring execution used by the CLI and Slack adapter."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from secure_sitemap_monitor.config import parse_config
from secure_sitemap_monitor.errors import ErrorCategory
from secure_sitemap_monitor.execution import run_targets
from secure_sitemap_monitor.http_client import HTTPResult


def _config(max_requests: int = 10):
    return parse_config(
        {
            "targets": [
                {
                    "id": "zulu",
                    "name": "Zulu",
                    "sitemap_url": "https://zulu.example/sitemap.xml",
                    "freshness_hours": 24,
                },
                {
                    "id": "alpha",
                    "name": "Alpha",
                    "sitemap_url": "https://alpha.example/sitemap.xml",
                    "freshness_hours": 24,
                },
            ],
            "limits": {
                "max_requests": max_requests,
                "global_concurrency": 1,
                "per_host_concurrency": 1,
            },
        }
    )


class _MemoryClient:
    def __init__(self) -> None:
        self.calls: list[str] = []
        stamp = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        self.body = (
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            f"<url><loc>https://pages.example/page</loc><lastmod>{stamp}</lastmod></url>"
            "</urlset>"
        ).encode()

    def get(self, url, *, target_id, request_guard=None, deadline=None):
        self.calls.append(target_id)
        if request_guard is not None:
            request_guard()
        return HTTPResult(self.body, 200, 0.001, "application/xml", target_id, 1)


def test_run_targets_uses_engine_and_sorts_report_targets() -> None:
    client = _MemoryClient()
    report = run_targets(_config(), ("zulu", "alpha"), client=client)  # type: ignore[arg-type]
    assert client.calls == ["zulu", "alpha"]
    assert [target.target_id for target in report.targets] == ["alpha", "zulu"]
    assert report.summary.target_count == 2
    assert report.summary.request_attempts == 2


def test_run_targets_applies_shared_request_budget_across_targets() -> None:
    report = run_targets(_config(max_requests=1), client=_MemoryClient())  # type: ignore[arg-type]
    assert report.summary.request_attempts == 1
    assert report.summary.failed_targets == 1
    assert report.status.value == "FAILED"
    assert report.targets[0].target_id == "alpha"
    assert report.targets[0].diagnostics[0].code == ErrorCategory.DEADLINE.value


def test_run_targets_rejects_duplicate_and_unknown_ids() -> None:
    config = _config()
    with pytest.raises(ValueError, match="duplicate"):
        run_targets(config, ("zulu", "zulu"), client=_MemoryClient())  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="unknown"):
        run_targets(config, ("missing",), client=_MemoryClient())  # type: ignore[arg-type]


def test_run_targets_empty_selection_uses_default_client_without_network(monkeypatch) -> None:
    class FakeClient:
        pass

    monkeypatch.setattr(
        "secure_sitemap_monitor.execution.SecureHTTPClient", lambda **kwargs: FakeClient()
    )
    report = run_targets(_config(), ())
    assert report.targets == ()
    assert report.summary.target_count == 0
