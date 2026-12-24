"""Accepted Slack requests run the production monitoring and report pipeline."""

from __future__ import annotations

import time
from datetime import UTC, datetime

import pytest
import trustme

import secure_sitemap_monitor.execution as execution
import secure_sitemap_monitor.http_client as http_client
import secure_sitemap_monitor.monitor as monitoring
import secure_sitemap_monitor.slack.app as slack_app
from secure_sitemap_monitor.http_client import SecureHTTPClient
from secure_sitemap_monitor.models import AppConfig, Limits, SlackSettings, Target
from secure_sitemap_monitor.slack.config import SlackConfig
from tests.e2e.conftest import sitemap_index, sitemap_url, urlset
from tests.integration.conftest import (
    TEST_HOST,
    answer_for,
    install_local_transport,
    make_server_context,
)
from tests.integration.https_server import ResponsePlan, SocketLedger
from tests.integration.slack_server import LocalCallbackHTTPS, LocalSlackHTTP
from tests.integration.test_slack_callback_tls import _delivery
from tests.integration.test_slack_http import _body, _post

pytestmark = [pytest.mark.e2e, pytest.mark.security, pytest.mark.network_local]


def test_signed_slack_request_runs_nested_monitor_and_delivers_accurate_private_report(
    monkeypatch,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    monitor_server = https_server_factory(make_server_context(tls_authority, (TEST_HOST,)))
    callback_authority = trustme.CA()
    callback_receiver = LocalCallbackHTTPS(
        make_server_context(callback_authority, ("hooks.slack.com",))
    ).start()
    resolver = answer_for(monitor_server)
    install_local_transport(monkeypatch, monitor_server, tls_authority, socket_ledger, resolver)
    monkeypatch.setattr(monitoring, "validate_url_syntax", http_client.validate_url_syntax)

    now_stamp = datetime.now(UTC).isoformat()
    monitor_server.set_route(
        "/healthy-root.xml",
        ResponsePlan(body=sitemap_index(sitemap_url(monitor_server, "/healthy-child.xml"))),
    )
    monitor_server.set_route(
        "/healthy-child.xml",
        ResponsePlan(body=urlset(("https://pages.example/current", now_stamp))),
    )
    monitor_server.set_route(
        "/partial-root.xml",
        ResponsePlan(
            body=sitemap_index(
                sitemap_url(monitor_server, "/partial-good.xml"),
                sitemap_url(monitor_server, "/partial-bad.xml"),
            )
        ),
    )
    monitor_server.set_route(
        "/partial-good.xml", ResponsePlan(body=urlset(("https://pages.example/partial", now_stamp)))
    )
    monitor_server.set_route(
        "/partial-bad.xml", ResponsePlan(status=503, body=b"local synthetic failure")
    )

    config = AppConfig(
        targets=(
            Target(
                "healthy",
                "Healthy synthetic target",
                f"https://{TEST_HOST}:{monitor_server.port}/healthy-root.xml",
                24,
            ),
            Target(
                "partial",
                "Partial synthetic target",
                f"https://{TEST_HOST}:{monitor_server.port}/partial-root.xml",
                24,
            ),
        ),
        limits=Limits(
            operation_timeout_seconds=2, retries=0, global_concurrency=2, per_host_concurrency=2
        ),
        slack=SlackSettings(),
    )
    production_run_targets = execution.run_targets

    def local_production_runner(selected: AppConfig, ids: tuple[str, ...]):
        client = SecureHTTPClient(
            connect_timeout=1, read_timeout=1, operation_timeout=2, retries=0, resolver=resolver
        )
        return production_run_targets(selected, ids, client=client)

    monkeypatch.setattr(slack_app, "run_targets", local_production_runner)
    callback_delivery = _delivery(callback_receiver, callback_authority)
    app = slack_app.create_app(
        slack_config=SlackConfig(
            "x" * 32,
            frozenset({"TEXAMPLE01"}),
            frozenset({"UEXAMPLE01"}),
            frozenset({"CEXAMPLE01"}),
            callback_deadline_seconds=1.0,
        ),
        monitor_config=config,
        delivery=callback_delivery,
        clock=time.time,
    )
    endpoint = LocalSlackHTTP(app).start()
    jobs = app.extensions["sitemap_slack_jobs"]
    try:
        status, ack = _post(endpoint.url, _body())
        assert status == 200 and "accepted" in str(ack["text"])
        jobs._queue.join()
        deadline = time.monotonic() + 2
        while not callback_receiver.requests and time.monotonic() < deadline:
            time.sleep(0.01)
        assert len(callback_receiver.requests) == 1
        method, path, raw, _ = callback_receiver.requests[0]
        assert method == "POST" and path.startswith("/commands/TEXAMPLE01/")
        message = raw.decode("utf-8")
        assert '"response_type":"ephemeral"' in message
        assert '"mrkdwn":false' in message
        assert "Sitemap monitor:" in message
        assert "Targets: 2" in message and "healthy" in message and "partial" in message
        assert "Partial target results: 1" in message
        assert "response_url" not in message and "syntheticCapability" not in message
        assert len(monitor_server.request_paths) == 5
        assert monitor_server.request_paths.count("/partial-bad.xml") == 1
        assert monitor_server.sni_names == [TEST_HOST] * 5
        assert callback_receiver.sni_names == ["hooks.slack.com"]
        assert len(monitor_server.accepted_peers) == 5
        assert all(peer[0] == monitor_server.host for peer in monitor_server.accepted_peers)
    finally:
        endpoint.close()
        jobs.shutdown()
        callback_receiver.close()
