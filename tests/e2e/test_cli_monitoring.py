"""End-to-end tests through config, real transport, monitor and report pipeline."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from html.parser import HTMLParser

import pytest
import trustme

from secure_sitemap_monitor.cli import _render, main
from tests.e2e.conftest import (
    sitemap_index,
    sitemap_url,
    urlset,
    wire_cli_to_local_server,
    write_config,
)
from tests.integration.conftest import answer_for, make_server_context
from tests.integration.https_server import ControlledTLSServer, ResponsePlan, SocketLedger

pytestmark = [pytest.mark.e2e, pytest.mark.security, pytest.mark.network_local]


class TextCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.text: list[str] = []
        self.tags: list[tuple[str, dict[str, str | None]]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, dict(attrs)))

    def handle_data(self, data: str) -> None:
        self.text.append(data)


def _serve_default(server: ControlledTLSServer, path: str, body: bytes) -> None:
    server.set_route(path, ResponsePlan(body=body))


def test_cli_runs_nested_real_pipeline_and_consistent_reports(
    monkeypatch,
    capsys,
    tmp_path,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(make_server_context(tls_authority))
    captured_reports = wire_cli_to_local_server(monkeypatch, server, tls_authority, socket_ledger)
    nested = sitemap_url(server, "/nested.xml")
    pages_a = sitemap_url(server, "/pages-a.xml")
    pages_b = sitemap_url(server, "/pages-b.xml")
    server.set_route("/root.xml", ResponsePlan(body=sitemap_index(nested)))
    server.set_route("/nested.xml", ResponsePlan(body=sitemap_index(pages_a, pages_b, pages_a)))
    _serve_default(
        server,
        "/pages-a.xml",
        urlset(
            ("https://pages.example/at-threshold", "2025-01-01"),
            ("https://pages.example/offset", "2025-01-02T01:00:00+01:00"),
        ),
    )
    _serve_default(
        server,
        "/pages-b.xml",
        urlset(
            ("https://pages.example/at-threshold", "2025-01-02T00:00:00Z"),
            ("https://pages.example/current", "2025-01-02T00:00:00+00:00"),
        ),
    )
    config = write_config(
        tmp_path / "healthy.toml",
        server,
        (
            (
                "healthy",
                'Healthy <script>alert("x")</script> Ω https://pages.example/private?api_key=never-report',
                "/root.xml",
                24,
            ),
        ),
        global_concurrency=2,
        per_host_concurrency=2,
    )

    assert main(["run", "--config", config, "--format", "json"]) == 0
    json_report = json.loads(capsys.readouterr().out)
    same_run_json = json.loads(_render(captured_reports[0], "json", False))
    assert same_run_json == json_report
    target = json_report["targets"][0]
    assert "never-report" not in target["display_name"]
    assert "?[redacted]" in target["display_name"]
    assert json_report["status"] == "HEALTHY"
    assert json_report["demonstration"] is False
    assert json_report["summary"] == {
        "target_count": 1,
        "healthy_targets": 1,
        "warning_targets": 0,
        "failed_targets": 0,
        "sitemap_documents": 4,
        "url_entries": 4,
        "fresh_entries": 4,
        "stale_entries": 0,
        "missing_lastmod": 0,
        "invalid_lastmod": 0,
        "future_lastmod": 0,
        "duplicate_urls": 1,
        "request_attempts": 4,
    }
    assert target["status"] == "FRESH" and target["partial"] is False
    assert target["sitemap_documents_skipped"] == 1
    assert target["valid_timestamps"] == 4
    assert target["newest_lastmod"] == "2025-01-02T00:00:00.000000Z"
    assert target["oldest_lastmod"] == "2025-01-01T00:00:00.000000Z"
    assert target["diagnostics"] == []
    assert server.request_paths.count("/pages-a.xml") == 1
    assert server.request_paths.count("/pages-b.xml") == 1
    assert server.request_paths[:2] == ["/root.xml", "/nested.xml"]
    assert len(server.request_paths) == target["request_attempts"] == 4

    assert main(["run", "--config", config, "--format", "console"]) == 0
    console_text = capsys.readouterr().out
    assert "Sitemap Monitor: HEALTHY" in console_text
    assert "Healthy: 1  Warning: 0  Failed: 0" in console_text
    assert "Sitemaps: 4  URLs: 4  Requests: 4" in console_text
    assert "Duplicates: 1" in console_text
    same_run_console = _render(captured_reports[0], "console", False)

    def normalize_console(output: str) -> list[str]:
        return [
            re.sub(r"duration=[0-9.]+s", "duration=<timing>", line)
            for line in output.splitlines()
            if not line.startswith("Run:")
        ]

    assert normalize_console(console_text) == normalize_console(same_run_console)

    output = tmp_path / "reports" / "monitor.html"
    output.parent.mkdir()
    assert main(["run", "--config", config, "--format", "html", "--output", str(output)]) == 0
    html = output.read_text(encoding="utf-8")
    same_run_html = TextCollector()
    same_run_html.feed(_render(captured_reports[0], "html", False))
    same_run_visible = re.sub(r"\s+", " ", " ".join(same_run_html.text))
    assert "never-report" not in html
    parsed = TextCollector()
    parsed.feed(html)
    visible = re.sub(r"\s+", " ", " ".join(parsed.text))
    assert "Targets 1" in visible and "Healthy 1" in visible
    assert "Sitemaps 4" in visible and "URL entries 4" in visible
    assert "Fresh 4" in visible and "Duplicates 1" in visible
    assert all(
        label in same_run_visible
        for label in (
            "Targets 1",
            "Healthy 1",
            "Sitemaps 4",
            "URL entries 4",
            "Fresh 4",
            "Duplicates 1",
        )
    )
    assert "HEALTHY" in visible and "Ω" in visible
    assert "<script" not in html.lower()
    assert not any(tag == "script" for tag, _ in parsed.tags)
    assert not any(
        tag in {"img", "script", "link", "iframe"}
        and any((value or "").lower().startswith(("http:", "https:")) for value in attrs.values())
        for tag, attrs in parsed.tags
    )
    assert len(server.request_paths) == 12
    assert socket_ledger.pool_closes == 12


def test_cli_selection_order_unknown_config_errors_and_subprocess_smoke(
    monkeypatch,
    capsys,
    tmp_path,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(make_server_context(tls_authority))
    wire_cli_to_local_server(monkeypatch, server, tls_authority, socket_ledger)
    _serve_default(server, "/zeta.xml", urlset(("https://pages.example/z", "2025-01-02")))
    _serve_default(server, "/alpha.xml", urlset(("https://pages.example/a", "2025-01-02")))
    config = write_config(
        tmp_path / "targets.toml",
        server,
        (("zeta", "Zulu", "/zeta.xml", 24), ("alpha", "Alpha", "/alpha.xml", 24)),
    )
    assert (
        main(
            ["run", "--config", config, "--target", "alpha", "--target", "zeta", "--format", "json"]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert [item["target_id"] for item in report["targets"]] == ["alpha", "zeta"]
    assert report["summary"]["request_attempts"] == 2
    assert server.request_paths == ["/zeta.xml", "/alpha.xml"]

    assert main(["run", "--config", config, "--target", "alpha", "--format", "json"]) == 0
    selected = json.loads(capsys.readouterr().out)
    assert [item["target_id"] for item in selected["targets"]] == ["alpha"]
    assert server.request_paths[-1] == "/alpha.xml"
    before = len(server.request_paths)
    assert main(["run", "--config", config, "--target", "unknown"]) == 2
    assert "Unknown target identifier" in capsys.readouterr().err
    assert len(server.request_paths) == before

    invalid = tmp_path / "invalid.toml"
    invalid.write_text("[targets", encoding="utf-8")
    assert main(["run", "--config", str(invalid)]) == 2
    assert "Invalid configuration" in capsys.readouterr().err
    assert len(server.request_paths) == before

    process = subprocess.run(
        [sys.executable, "-m", "secure_sitemap_monitor.cli", "--version"],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert process.returncode == 0
    assert "secure-sitemap-monitor 0.1.0.dev0" in process.stdout


@pytest.mark.parametrize(
    ("status_code", "diagnostic"),
    [
        (404, "http_status_failure"),
        (429, "http_status_failure"),
        (500, "http_status_failure"),
    ],
)
def test_http_failures_keep_reports_and_return_checks_failed(
    monkeypatch,
    capsys,
    tmp_path,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
    status_code: int,
    diagnostic: str,
) -> None:
    server = https_server_factory(make_server_context(tls_authority))
    wire_cli_to_local_server(monkeypatch, server, tls_authority, socket_ledger)
    server.set_route("/bad.xml", ResponsePlan(status=status_code, body=b"synthetic failure"))
    _serve_default(server, "/good.xml", urlset(("https://pages.example/good", "2025-01-02")))
    config = write_config(
        tmp_path / "partial.toml",
        server,
        (("bad", "Bad", "/bad.xml", 24), ("good", "Good", "/good.xml", 24)),
    )

    assert main(["run", "--config", config, "--format", "json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "FAILED"
    assert report["summary"]["healthy_targets"] == 1
    assert report["summary"]["failed_targets"] == 1
    bad = next(item for item in report["targets"] if item["target_id"] == "bad")
    good = next(item for item in report["targets"] if item["target_id"] == "good")
    assert bad["status"] == "FETCH_ERROR" and bad["partial"] is True
    assert bad["diagnostics"][0]["code"] == diagnostic
    assert good["status"] == "FRESH" and good["partial"] is False
    assert set(server.request_paths) == {"/bad.xml", "/good.xml"}


@pytest.mark.parametrize(
    ("body", "plan", "status", "diagnostic"),
    [
        (b"<broken", ResponsePlan(), "PARSE_ERROR", "transport_failure"),
        (
            b'<urlset xmlns="urn:wrong"></urlset>',
            ResponsePlan(),
            "PARSE_ERROR",
            "transport_failure",
        ),
        (b"", ResponsePlan(omit_content_length=True), "PARSE_ERROR", "transport_failure"),
        (
            urlset(("https://pages.example/big", "2025-01-02")),
            ResponsePlan(content_length=5000),
            "LIMIT_EXCEEDED",
            "response_size_limit",
        ),
        (
            urlset(("https://pages.example/encoded", "2025-01-02")),
            ResponsePlan(headers=(("Content-Encoding", "gzip"),)),
            "FETCH_ERROR",
            "unsupported_content_encoding",
        ),
    ],
)
def test_parse_size_and_encoding_failures_are_classified(
    monkeypatch,
    capsys,
    tmp_path,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
    body: bytes,
    plan: ResponsePlan,
    status: str,
    diagnostic: str,
) -> None:
    server = https_server_factory(make_server_context(tls_authority))
    wire_cli_to_local_server(monkeypatch, server, tls_authority, socket_ledger)
    server.set_route(
        "/root.xml",
        ResponsePlan(
            status=plan.status,
            body=body,
            headers=plan.headers,
            omit_content_length=plan.omit_content_length,
            content_length=plan.content_length,
        ),
    )
    config = write_config(tmp_path / "failure.toml", server, (("bad", "Bad", "/root.xml", 24),))

    assert main(["run", "--config", config, "--format", "json"]) == 1
    report = json.loads(capsys.readouterr().out)
    target = report["targets"][0]
    assert target["status"] == status
    assert target["partial"] is True
    assert target["diagnostics"][0]["code"] == diagnostic
    assert server.request_paths == ["/root.xml"]


def test_missing_invalid_future_timestamps_and_exact_boundary(
    monkeypatch,
    capsys,
    tmp_path,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(make_server_context(tls_authority))
    wire_cli_to_local_server(monkeypatch, server, tls_authority, socket_ledger)
    _serve_default(server, "/exact.xml", urlset(("https://p.example/exact", "2025-01-01")))
    _serve_default(server, "/missing.xml", urlset(("https://p.example/missing", None)))
    _serve_default(server, "/invalid.xml", urlset(("https://p.example/invalid", "not-a-date")))
    _serve_default(
        server, "/future.xml", urlset(("https://p.example/future", "2030-01-01T00:00:00Z"))
    )
    _serve_default(server, "/stale.xml", urlset(("https://p.example/stale", "2024-01-01")))
    config = write_config(
        tmp_path / "timestamps.toml",
        server,
        (
            ("exact", "Exact", "/exact.xml", 24),
            ("missing", "Missing", "/missing.xml", 24),
            ("invalid", "Invalid", "/invalid.xml", 24),
            ("future", "Future", "/future.xml", 24),
            ("stale", "Stale", "/stale.xml", 24),
        ),
    )

    assert main(["run", "--config", config, "--format", "json"]) == 1
    report = json.loads(capsys.readouterr().out)
    statuses = {item["target_id"]: item["status"] for item in report["targets"]}
    assert statuses == {
        "exact": "FRESH",
        "future": "FUTURE_LASTMOD",
        "invalid": "INVALID_LASTMOD",
        "missing": "MISSING_LASTMOD",
        "stale": "STALE",
    }
    assert report["summary"]["healthy_targets"] == 1
    assert report["summary"]["warning_targets"] == 4
    assert report["summary"]["missing_lastmod"] == 1
    assert report["summary"]["invalid_lastmod"] == 1
    assert report["summary"]["future_lastmod"] == 1
    assert report["summary"]["stale_entries"] == 1
    assert len(server.request_paths) == 5


def test_cross_origin_depth_and_sitemap_count_limits_fail_closed(
    monkeypatch,
    capsys,
    tmp_path,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(make_server_context(tls_authority))
    wire_cli_to_local_server(monkeypatch, server, tls_authority, socket_ledger)
    server.set_route(
        "/cross.xml",
        ResponsePlan(body=sitemap_index("https://outside.phase051.test/child.xml")),
    )
    server.set_route("/child.xml", ResponsePlan(body=urlset(("https://p.example/x", "2025-01-02"))))
    server.set_route(
        "/depth.xml", ResponsePlan(body=sitemap_index(sitemap_url(server, "/child.xml")))
    )
    server.set_route(
        "/count.xml", ResponsePlan(body=sitemap_index(sitemap_url(server, "/child.xml")))
    )

    cross_config = write_config(
        tmp_path / "cross.toml", server, (("cross", "Cross", "/cross.xml", 24),)
    )
    assert main(["run", "--config", cross_config, "--format", "json"]) == 1
    cross = json.loads(capsys.readouterr().out)["targets"][0]
    assert cross["status"] == "SECURITY_POLICY_FAILURE"
    assert cross["diagnostics"][0]["code"] == "cross_origin_denied"
    assert server.request_paths == ["/cross.xml"]

    depth_config = write_config(
        tmp_path / "depth.toml",
        server,
        (("depth", "Depth", "/depth.xml", 24),),
        max_recursion_depth=0,
    )
    assert main(["run", "--config", depth_config, "--format", "json"]) == 1
    depth = json.loads(capsys.readouterr().out)["targets"][0]
    assert depth["status"] == "LIMIT_EXCEEDED"
    assert depth["diagnostics"][0]["code"] == "recursion_depth_limit"
    assert server.request_paths[-1] == "/depth.xml"

    count_config = write_config(
        tmp_path / "count.toml",
        server,
        (("count", "Count", "/count.xml", 24),),
        max_sitemaps=1,
    )
    assert main(["run", "--config", count_config, "--format", "json"]) == 1
    count = json.loads(capsys.readouterr().out)["targets"][0]
    assert count["status"] == "LIMIT_EXCEEDED"
    assert count["diagnostics"][0]["code"] == "sitemap_count_limit"
    assert server.request_paths[-1] == "/count.xml"


def test_cycle_and_duplicate_sitemap_references_are_counted_independently(
    monkeypatch,
    capsys,
    tmp_path,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(make_server_context(tls_authority))
    wire_cli_to_local_server(monkeypatch, server, tls_authority, socket_ledger)
    page = sitemap_url(server, "/page.xml")
    server.set_route(
        "/root.xml", ResponsePlan(body=sitemap_index(sitemap_url(server, "/root.xml"), page, page))
    )
    _serve_default(server, "/page.xml", urlset(("https://p.example/once", "2025-01-02")))
    config = write_config(tmp_path / "cycle.toml", server, (("cycle", "Cycle", "/root.xml", 24),))

    assert main(["run", "--config", config, "--format", "json"]) == 0
    target = json.loads(capsys.readouterr().out)["targets"][0]
    assert target["sitemap_documents_processed"] == 2
    assert target["sitemap_documents_skipped"] == 2
    assert target["url_entries"] == 1
    assert target["request_attempts"] == len(server.request_paths) == 2
    assert server.request_paths.count("/root.xml") == 1
    assert server.request_paths.count("/page.xml") == 1


def test_tls_rejection_is_reported_without_retry_or_untrusted_request(
    monkeypatch,
    capsys,
    tmp_path,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(make_server_context(tls_authority))
    wire_cli_to_local_server(monkeypatch, server, trustme.CA(), socket_ledger)
    _serve_default(server, "/secure.xml", urlset(("https://p.example/secret", "2025-01-02")))
    config = write_config(
        tmp_path / "untrusted.toml",
        server,
        (("untrusted", "Untrusted", "/secure.xml", 24),),
        retries=3,
    )

    assert main(["run", "--config", config, "--format", "json"]) == 1
    target = json.loads(capsys.readouterr().out)["targets"][0]
    assert target["status"] == "FETCH_ERROR"
    assert target["request_attempts"] == 1
    assert target["diagnostics"][0]["code"] == "tls_verification_failure"
    assert server.request_paths == []
    assert len(socket_ledger.attempts) == 1


def test_run_wide_request_budget_is_shared_between_targets(
    monkeypatch,
    capsys,
    tmp_path,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(make_server_context(tls_authority))
    wire_cli_to_local_server(monkeypatch, server, tls_authority, socket_ledger)
    _serve_default(server, "/first.xml", urlset(("https://p.example/first", "2025-01-02")))
    _serve_default(server, "/second.xml", urlset(("https://p.example/second", "2025-01-02")))
    config = write_config(
        tmp_path / "shared-budget.toml",
        server,
        (("first", "First", "/first.xml", 24), ("second", "Second", "/second.xml", 24)),
        max_requests=1,
    )

    assert main(["run", "--config", config, "--format", "json"]) == 1
    report = json.loads(capsys.readouterr().out)
    targets = {item["target_id"]: item for item in report["targets"]}
    assert targets["first"]["status"] == "FRESH"
    assert targets["second"]["status"] == "LIMIT_EXCEEDED"
    assert report["summary"]["request_attempts"] == len(server.request_paths) == 1
    assert server.request_paths == ["/first.xml"]


def test_redirect_attempt_is_in_shared_request_budget(
    monkeypatch,
    capsys,
    tmp_path,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(make_server_context(tls_authority))
    wire_cli_to_local_server(monkeypatch, server, tls_authority, socket_ledger)
    server.set_route(
        "/redirect.xml",
        ResponsePlan(
            status=302,
            body=b"",
            headers=(("Location", sitemap_url(server, "/final.xml")),),
        ),
    )
    _serve_default(server, "/final.xml", urlset(("https://p.example/a", "2025-01-02")))
    config = write_config(
        tmp_path / "budget.toml",
        server,
        (("budget", "Budget", "/redirect.xml", 24),),
        max_requests=1,
    )

    assert main(["run", "--config", config, "--format", "json"]) == 1
    target = json.loads(capsys.readouterr().out)["targets"][0]
    assert target["status"] == "LIMIT_EXCEEDED"
    assert target["request_attempts"] == 1
    assert target["diagnostics"][0]["code"] == "deadline_exceeded"
    assert server.request_paths == ["/redirect.xml"]
    assert len(server.request_paths) == target["request_attempts"]


def test_transient_dns_retry_and_retry_exhaustion_are_budgeted(
    monkeypatch,
    capsys,
    tmp_path,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(make_server_context(tls_authority))
    base_resolver = answer_for(server)
    calls = 0

    def one_failure(host: str, port: int, *, type: int = 1):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise OSError("synthetic first DNS attempt")
        return base_resolver(host, port, type=type)

    wire_cli_to_local_server(
        monkeypatch, server, tls_authority, socket_ledger, resolver=one_failure
    )
    _serve_default(server, "/retry.xml", urlset(("https://p.example/retry", "2025-01-02")))
    config = write_config(
        tmp_path / "retry.toml",
        server,
        (("retry", "Retry", "/retry.xml", 24),),
        retries=1,
        max_requests=2,
    )
    assert main(["run", "--config", config, "--format", "json"]) == 0
    retry = json.loads(capsys.readouterr().out)["targets"][0]
    assert retry["request_attempts"] == 2
    assert retry["status"] == "FRESH"
    assert calls == 2 and server.request_paths == ["/retry.xml"]


def test_retry_exhaustion_stops_before_any_unbudgeted_socket_request(
    monkeypatch,
    capsys,
    tmp_path,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(make_server_context(tls_authority))
    calls = 0

    def failing_resolver(host: str, port: int, *, type: int = 1):
        nonlocal calls
        calls += 1
        raise OSError("synthetic repeated resolver error")

    wire_cli_to_local_server(
        monkeypatch, server, tls_authority, socket_ledger, resolver=failing_resolver
    )
    config = write_config(
        tmp_path / "exhausted.toml",
        server,
        (("exhausted", "Exhausted", "/never-reached.xml", 24),),
        retries=2,
        max_requests=3,
    )

    assert main(["run", "--config", config, "--format", "json"]) == 1
    target = json.loads(capsys.readouterr().out)["targets"][0]
    assert target["status"] == "FETCH_ERROR"
    assert target["request_attempts"] == calls == 3
    assert target["diagnostics"][0]["code"] == "dns_failure"
    assert server.request_paths == []
    assert socket_ledger.pool_closes == 3


def test_actual_concurrent_sitemap_fetches_obey_per_host_limit(
    monkeypatch,
    capsys,
    tmp_path,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(make_server_context(tls_authority))
    wire_cli_to_local_server(monkeypatch, server, tls_authority, socket_ledger)
    children = tuple(sitemap_url(server, f"/child-{index}.xml") for index in range(6))
    server.set_route("/concurrent.xml", ResponsePlan(body=sitemap_index(*children)))
    for index in range(6):
        server.set_route(
            f"/child-{index}.xml",
            ResponsePlan(
                body=urlset((f"https://p.example/{index}", "2025-01-02")),
                header_delay=0.08,
            ),
        )
    config = write_config(
        tmp_path / "concurrent.toml",
        server,
        (("concurrent", "Concurrent", "/concurrent.xml", 24),),
        global_concurrency=4,
        per_host_concurrency=2,
    )

    assert main(["run", "--config", config, "--format", "json"]) == 0
    target = json.loads(capsys.readouterr().out)["targets"][0]
    assert target["sitemap_documents_processed"] == 7
    assert target["request_attempts"] == len(server.request_paths) == 7
    assert target["url_entries"] == 6 and target["fresh_entries"] == 6
    assert 1 < server.peak_active_handlers <= 2
    assert server.active_handlers == 0


def test_request_budget_stays_bounded_during_concurrent_traversal(
    monkeypatch,
    capsys,
    tmp_path,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(make_server_context(tls_authority))
    wire_cli_to_local_server(monkeypatch, server, tls_authority, socket_ledger)
    children = tuple(sitemap_url(server, f"/budget-{index}.xml") for index in range(6))
    server.set_route("/root.xml", ResponsePlan(body=sitemap_index(*children)))
    for index in range(6):
        _serve_default(
            server,
            f"/budget-{index}.xml",
            urlset((f"https://p.example/{index}", "2025-01-02")),
        )
    config = write_config(
        tmp_path / "concurrent-budget.toml",
        server,
        (("budget", "Budget", "/root.xml", 24),),
        max_requests=3,
        global_concurrency=4,
        per_host_concurrency=2,
    )

    assert main(["run", "--config", config, "--format", "json"]) == 1
    target = json.loads(capsys.readouterr().out)["targets"][0]
    assert target["status"] == "LIMIT_EXCEEDED"
    assert target["request_attempts"] == 3
    assert target["sitemap_documents_processed"] == 3
    assert len(server.request_paths) == 3
    assert server.request_paths.count("/root.xml") == 1
    assert server.peak_active_handlers <= 2
    assert server.active_handlers == 0


def test_monitoring_deadline_across_nested_documents_is_limit_failure(
    monkeypatch,
    capsys,
    tmp_path,
    record_property,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(make_server_context(tls_authority))
    wire_cli_to_local_server(monkeypatch, server, tls_authority, socket_ledger)
    server.set_route(
        "/root.xml",
        ResponsePlan(
            body=sitemap_index(sitemap_url(server, "/slow.xml")),
            header_delay=0.12,
        ),
    )
    server.set_route(
        "/slow.xml",
        ResponsePlan(
            body=urlset(("https://p.example/slow", "2025-01-02")),
            header_delay=0.5,
        ),
    )
    config = write_config(
        tmp_path / "deadline.toml",
        server,
        (("deadline", "Deadline", "/root.xml", 24),),
        operation_timeout_seconds=0.3,
        read_timeout_seconds=0.25,
    )

    import time

    started = time.monotonic()
    assert main(["run", "--config", config, "--format", "json"]) == 1
    elapsed = time.monotonic() - started
    report = json.loads(capsys.readouterr().out)
    target = report["targets"][0]
    record_property("configured_monitoring_deadline_seconds", 0.3)
    record_property("observed_elapsed_seconds", round(elapsed, 3))
    assert target["status"] == "LIMIT_EXCEEDED"
    assert target["diagnostics"][0]["code"] == "deadline_exceeded"
    assert target["sitemap_documents_processed"] == 1
    assert target["request_attempts"] == 2
    assert elapsed < 0.5
    assert server.request_paths == ["/root.xml", "/slow.xml"]


def test_report_file_overwrite_policy_and_subprocess_usage_codes(
    monkeypatch,
    capsys,
    tmp_path,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(make_server_context(tls_authority))
    wire_cli_to_local_server(monkeypatch, server, tls_authority, socket_ledger)
    _serve_default(server, "/file.xml", urlset(("https://p.example/file", "2025-01-02")))
    config = write_config(tmp_path / "file.toml", server, (("file", "File", "/file.xml", 24),))
    output = tmp_path / "report.json"
    assert main(["run", "--config", config, "--format", "json", "--output", str(output)]) == 0
    first = output.read_text(encoding="utf-8")
    assert json.loads(first)["status"] == "HEALTHY"
    assert main(["run", "--config", config, "--format", "json", "--output", str(output)]) == 3
    assert "Could not write report" in capsys.readouterr().err
    assert output.read_text(encoding="utf-8") == first
    assert (
        main(["run", "--config", config, "--format", "json", "--output", str(output), "--force"])
        == 0
    )
    assert json.loads(output.read_text(encoding="utf-8"))["status"] == "HEALTHY"
    leftovers = list(tmp_path.glob(".sitemap-report-*"))
    assert leftovers == []
