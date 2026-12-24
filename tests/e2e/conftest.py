"""Shared loopback-only fixtures for integrated monitoring CLI tests."""

from __future__ import annotations

import ipaddress
import json
import socket
import ssl
from collections.abc import Callable, Iterator
from datetime import UTC, datetime

import pytest
import trustme

import secure_sitemap_monitor.cli as cli
import secure_sitemap_monitor.execution as execution
import secure_sitemap_monitor.http_client as http_client
import secure_sitemap_monitor.monitor as monitoring
from secure_sitemap_monitor.http_client import SecureHTTPClient
from secure_sitemap_monitor.reporting.models import RunReport
from tests.integration.conftest import (
    TEST_HOST,
    answer_for,
    install_local_transport,
)
from tests.integration.https_server import ControlledTLSServer, ResponsePlan, SocketLedger

FIXED_NOW = datetime(2025, 1, 2, tzinfo=UTC)


@pytest.fixture(autouse=True)
def e2e_network_guard(monkeypatch: pytest.MonkeyPatch, socket_ledger: SocketLedger) -> None:
    """Reject system DNS and all non-loopback sockets in E2E cases."""
    original_getaddrinfo = socket.getaddrinfo
    original_connect = socket.socket.connect

    def check_loopback(host: object) -> None:
        try:
            address = ipaddress.ip_address(str(host).split("%", maxsplit=1)[0])
        except ValueError as error:
            raise AssertionError("E2E test attempted uncontrolled hostname DNS") from error
        if not address.is_loopback:
            raise AssertionError("E2E test attempted a non-loopback connection")

    def guarded_getaddrinfo(host: object, *args: object, **kwargs: object):
        check_loopback(host)
        return original_getaddrinfo(host, *args, **kwargs)

    def guarded_connect(connection: socket.socket, address: object) -> None:
        if not isinstance(address, tuple) or not address:
            raise AssertionError("E2E test attempted a non-IP socket connection")
        check_loopback(address[0])
        original_connect(connection, address)
        socket_ledger.attempts.append((address, connection.getpeername()))

    monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)
    monkeypatch.setattr(socket.socket, "connect", guarded_connect)


@pytest.fixture
def tls_authority() -> trustme.CA:
    return trustme.CA()


@pytest.fixture
def socket_ledger() -> SocketLedger:
    return SocketLedger()


@pytest.fixture
def https_server_factory() -> Iterator[
    Callable[[ssl.SSLContext, tuple[ResponsePlan, ...]], ControlledTLSServer]
]:
    servers: list[ControlledTLSServer] = []

    def start(context: ssl.SSLContext, plans: tuple[ResponsePlan, ...] = ()) -> ControlledTLSServer:
        server = ControlledTLSServer(context, plans).start()
        servers.append(server)
        return server

    yield start
    for server in reversed(servers):
        server.close()


def wire_cli_to_local_server(
    monkeypatch: pytest.MonkeyPatch,
    server: ControlledTLSServer,
    authority: trustme.CA,
    ledger: SocketLedger,
    *,
    resolver=None,
    client_options: dict[str, object] | None = None,
) -> list[RunReport]:
    """Inject local DNS/trust and a deterministic clock around the real pipeline."""
    selected_resolver = resolver or answer_for(server)
    install_local_transport(monkeypatch, server, authority, ledger, selected_resolver)
    # The test-only syntax policy is also injected where the monitor validates
    # each queued sitemap URL. It remains exact to this host and ephemeral port.
    monkeypatch.setattr(monitoring, "validate_url_syntax", http_client.validate_url_syntax)
    production_monitor = execution.SitemapMonitor

    class FixedClockMonitor(production_monitor):
        def __init__(self, config, client):
            super().__init__(config, client, clock=lambda: FIXED_NOW)

    monkeypatch.setattr(execution, "SitemapMonitor", FixedClockMonitor)
    production_runner = execution.run_targets
    reports: list[RunReport] = []

    def run_with_injected_client(config, target_ids):
        client = SecureHTTPClient(
            connect_timeout=config.limits.connect_timeout_seconds,
            read_timeout=config.limits.read_timeout_seconds,
            operation_timeout=config.limits.operation_timeout_seconds,
            max_response_bytes=config.limits.max_response_bytes,
            retries=config.limits.retries,
            resolver=selected_resolver,
            sleep=lambda _delay: None,
            random_value=lambda: 0.0,
            **(client_options or {}),
        )
        report = production_runner(config, target_ids, client=client)
        reports.append(report)
        return report

    # This is only a dependency-injection wrapper.  It calls the production
    # run_targets, monitor, transport, parser and report code without stubs.
    monkeypatch.setattr(cli, "run_targets", run_with_injected_client)
    return reports


def sitemap_url(server: ControlledTLSServer, path: str) -> str:
    return f"https://{TEST_HOST}:{server.port}{path}"


def urlset(*entries: tuple[str, str | None]) -> bytes:
    body = ['<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for location, lastmod in entries:
        body.append(f"<url><loc>{location}</loc>")
        if lastmod is not None:
            body.append(f"<lastmod>{lastmod}</lastmod>")
        body.append("</url>")
    body.append("</urlset>")
    return "".join(body).encode("utf-8")


def sitemap_index(*locations: str) -> bytes:
    body = ['<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    body.extend(f"<sitemap><loc>{location}</loc></sitemap>" for location in locations)
    body.append("</sitemapindex>")
    return "".join(body).encode("utf-8")


def write_config(
    path,
    server: ControlledTLSServer,
    targets: tuple[tuple[str, str, str, int], ...],
    *,
    max_requests: int = 30,
    max_recursion_depth: int = 5,
    max_sitemaps: int = 20,
    retries: int = 0,
    global_concurrency: int = 4,
    per_host_concurrency: int = 2,
    operation_timeout_seconds: float = 2.0,
    read_timeout_seconds: float = 1.0,
) -> str:
    lines: list[str] = []
    for identifier, name, route, freshness in targets:
        lines.extend(
            [
                "[[targets]]",
                f"id = {json.dumps(identifier, ensure_ascii=False)}",
                f"name = {json.dumps(name, ensure_ascii=False)}",
                f'sitemap_url = "{sitemap_url(server, route)}"',
                f"freshness_hours = {freshness}",
                "",
            ]
        )
    lines.extend(
        [
            "[limits]",
            "connect_timeout_seconds = 0.2",
            f"read_timeout_seconds = {read_timeout_seconds}",
            f"operation_timeout_seconds = {operation_timeout_seconds}",
            "max_response_bytes = 4096",
            f"max_recursion_depth = {max_recursion_depth}",
            f"max_sitemaps = {max_sitemaps}",
            f"max_requests = {max_requests}",
            f"retries = {retries}",
            f"global_concurrency = {global_concurrency}",
            f"per_host_concurrency = {per_host_concurrency}",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")
    return str(path)
