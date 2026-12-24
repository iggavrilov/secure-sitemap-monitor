"""Ephemeral test CA, loopback HTTPS server, and external-network guard."""

from __future__ import annotations

import ipaddress
import socket
import ssl
from collections.abc import Callable, Iterator
from datetime import datetime
from urllib.parse import urlsplit

import pytest
import trustme

import secure_sitemap_monitor.http_client as http_client
from secure_sitemap_monitor.errors import ErrorCategory, TransportError
from secure_sitemap_monitor.url_policy import Resolver, ValidatedURL

from .https_server import ControlledTLSServer, ResponsePlan, SocketLedger

TEST_HOST = "phase051.test"


@pytest.fixture(autouse=True)
def local_network_guard(monkeypatch: pytest.MonkeyPatch, socket_ledger: SocketLedger) -> None:
    """Reject all system DNS and socket connects except literal loopback addresses."""
    original_getaddrinfo = socket.getaddrinfo
    original_connect = socket.socket.connect

    def assert_loopback(host: object) -> None:
        try:
            address = ipaddress.ip_address(str(host).split("%", maxsplit=1)[0])
        except ValueError as error:
            raise AssertionError("integration suite attempted hostname DNS") from error
        if not address.is_loopback:
            raise AssertionError("integration suite attempted a non-loopback connection")

    def guarded_getaddrinfo(host: object, *args: object, **kwargs: object):
        assert_loopback(host)
        return original_getaddrinfo(host, *args, **kwargs)

    def guarded_connect(connection: socket.socket, address: object) -> None:
        if not isinstance(address, tuple) or not address:
            raise AssertionError("integration suite attempted a non-IP socket connect")
        assert_loopback(address[0])
        if socket_ledger.before_connect is not None:
            socket_ledger.before_connect(address)
        original_connect(connection, address)
        socket_ledger.attempts.append((address, connection.getpeername()))

    monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)
    monkeypatch.setattr(socket.socket, "connect", guarded_connect)


@pytest.fixture
def socket_ledger() -> SocketLedger:
    return SocketLedger()


@pytest.fixture
def tls_authority() -> trustme.CA:
    return trustme.CA()


@pytest.fixture
def https_server_factory() -> Iterator[
    Callable[[ssl.SSLContext, tuple[ResponsePlan, ...], int], ControlledTLSServer]
]:
    servers: list[ControlledTLSServer] = []

    def start(
        context: ssl.SSLContext,
        plans: tuple[ResponsePlan, ...] = (),
        family: int = socket.AF_INET,
    ) -> ControlledTLSServer:
        server = ControlledTLSServer(context, plans, family=family).start()
        servers.append(server)
        return server

    yield start
    for server in reversed(servers):
        server.close()


def make_server_context(
    authority: trustme.CA,
    identities: tuple[str, ...] = (TEST_HOST,),
    *,
    not_before: datetime | None = None,
    not_after: datetime | None = None,
) -> ssl.SSLContext:
    certificate = authority.issue_cert(
        *identities,
        not_before=not_before,
        not_after=not_after,
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    with certificate.private_key_and_cert_chain_pem.tempfile() as cert_path:
        context.load_cert_chain(str(cert_path))
    return context


def make_client_context(authority: trustme.CA) -> ssl.SSLContext:
    context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH)
    authority.configure_trust(context)
    if context.verify_mode != ssl.CERT_REQUIRED or not context.check_hostname:
        raise AssertionError("test client must retain certificate and hostname verification")
    return context


def answer_for(server: ControlledTLSServer) -> Resolver:
    def resolve(host: str, port: int, *, type: int = socket.SOCK_STREAM):
        if host != TEST_HOST or port != 443 or type != socket.SOCK_STREAM:
            raise AssertionError("unexpected test resolver arguments")
        if server.address_family == socket.AF_INET:
            sockaddr: tuple[object, ...] = (server.host, 443)
        else:
            sockaddr = (server.host, 443, 0, 0)
        return [(server.address_family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", sockaddr)]

    return resolve


def install_local_transport(
    monkeypatch: pytest.MonkeyPatch,
    server: ControlledTLSServer,
    authority: trustme.CA,
    ledger: SocketLedger,
    resolver: Resolver,
) -> None:
    """Inject an exact host/port/loopback policy while retaining real HTTP/TLS/socket code."""
    production_validator = http_client.validate_url_syntax
    production_resolver = http_client.resolve_public_addresses
    tls_context = make_client_context(authority)
    production_pool = http_client._PinnedPool

    def local_url_policy(value: str) -> ValidatedURL:
        try:
            parsed = urlsplit(value)
            port = parsed.port
        except ValueError:
            return production_validator(value)
        if parsed.hostname != TEST_HOST:
            return production_validator(value)
        if (
            parsed.scheme != "https"
            or parsed.username is not None
            or parsed.password is not None
            or parsed.fragment
            or port != server.port
        ):
            raise TransportError(ErrorCategory.DESTINATION, "local test URL rejected")
        return ValidatedURL(value, TEST_HOST, server.port)

    def local_resolve(host: str, selected_resolver: Resolver | None = None) -> tuple[str, ...]:
        if host != TEST_HOST:
            return production_resolver(host, selected_resolver)
        if selected_resolver is None:
            raise AssertionError("the local server requires the injected test resolver")
        answers = selected_resolver(host, 443, type=socket.SOCK_STREAM)
        addresses = tuple(dict.fromkeys(str(item[4][0]) for item in answers))
        expected = str(ipaddress.ip_address(server.host))
        if not addresses or any(address != expected for address in addresses):
            raise TransportError(ErrorCategory.DESTINATION, "test resolver escaped loopback")
        return addresses

    class TrackingPinnedPool(production_pool):
        ConnectionCls = type(
            "TrackingPinnedConnection",
            (production_pool.ConnectionCls,),
            {
                "connect": lambda connection: _track_connection_connect(
                    connection, ledger, production_pool.ConnectionCls
                )
            },
        )

        def __init__(self, *args: object, **kwargs: object) -> None:
            kwargs["ssl_context"] = tls_context
            super().__init__(*args, **kwargs)

        def urlopen(self, *args: object, **kwargs: object):
            return super().urlopen(*args, **kwargs)

        def close(self) -> None:
            try:
                super().close()
            finally:
                ledger.pool_closes += 1

    monkeypatch.setattr(http_client, "validate_url_syntax", local_url_policy)
    monkeypatch.setattr(http_client, "resolve_public_addresses", local_resolve)
    monkeypatch.setattr(http_client, "_PinnedPool", TrackingPinnedPool)


def _track_connection_connect(connection, ledger: SocketLedger, connection_class) -> None:
    connection_class.connect(connection)
    if connection.sock is not None:
        ledger.sockets.append(connection.sock)
