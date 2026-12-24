"""Real loopback TLS handshakes, certificate identity and destination pinning."""

from __future__ import annotations

import ipaddress
import socket
import ssl
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import trustme

from secure_sitemap_monitor.errors import ErrorCategory, TransportError
from secure_sitemap_monitor.http_client import SecureHTTPClient
from secure_sitemap_monitor.url_policy import resolve_public_addresses

from .conftest import TEST_HOST, answer_for, install_local_transport, make_server_context
from .https_server import ControlledTLSServer, ResponsePlan, SocketLedger

pytestmark = [
    pytest.mark.integration,
    pytest.mark.security,
    pytest.mark.network_local,
]


def _url(server: ControlledTLSServer, path: str = "/map.xml") -> str:
    return f"https://{TEST_HOST}:{server.port}{path}"


@pytest.mark.parametrize(
    "family",
    [
        pytest.param(socket.AF_INET, id="ipv4-loopback"),
        pytest.param(socket.AF_INET6, id="ipv6-loopback"),
    ],
)
def test_trusted_tls_handshake_preserves_sni_and_pins_real_socket(
    monkeypatch,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
    family: int,
) -> None:
    context = make_server_context(tls_authority)
    try:
        server = https_server_factory(context, (ResponsePlan(body=b"trusted"),), family)
    except OSError as error:
        if family == socket.AF_INET6:
            pytest.skip(f"IPv6 loopback unavailable: {type(error).__name__}")
        raise
    resolver = answer_for(server)
    install_local_transport(monkeypatch, server, tls_authority, socket_ledger, resolver)

    result = SecureHTTPClient(retries=0, resolver=resolver).get(_url(server), target_id="local")

    assert result.body == b"trusted"
    assert server.sni_names == [TEST_HOST]
    assert server.request_paths == ["/map.xml"]
    assert len(socket_ledger.attempts) == 1
    destination, peer = socket_ledger.attempts[0]
    assert destination[0] == server.host
    assert peer[0] == server.host
    assert socket_ledger.pool_closes == 1
    assert socket_ledger.sockets and all(sock.fileno() == -1 for sock in socket_ledger.sockets)


@pytest.mark.parametrize("failure", ["hostname", "untrusted", "expired"])
def test_certificate_failures_are_classified_without_retry(
    monkeypatch,
    https_server_factory,
    socket_ledger: SocketLedger,
    failure: str,
) -> None:
    server_authority = trustme.CA()
    client_authority = trustme.CA() if failure == "untrusted" else server_authority
    identities = ("wrong.phase051.test",) if failure == "hostname" else (TEST_HOST,)
    now = datetime.now(UTC)
    context = make_server_context(
        server_authority,
        identities,
        not_before=now - timedelta(days=5) if failure == "expired" else None,
        not_after=now - timedelta(days=1) if failure == "expired" else None,
    )
    server = https_server_factory(context, (ResponsePlan(body=b"never-delivered"),))
    resolver = answer_for(server)
    install_local_transport(monkeypatch, server, client_authority, socket_ledger, resolver)

    with pytest.raises(TransportError) as raised:
        SecureHTTPClient(retries=3, resolver=resolver).get(_url(server), target_id="local")

    assert raised.value.category is ErrorCategory.TLS
    assert len(socket_ledger.attempts) == 1
    assert socket_ledger.pool_closes == 1
    assert server.request_paths == []
    assert server.sni_names == [TEST_HOST]


def test_non_tls_peer_is_a_permanent_tls_failure(
    monkeypatch,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(
        make_server_context(tls_authority), (ResponsePlan(plaintext=True),)
    )
    resolver = answer_for(server)
    install_local_transport(monkeypatch, server, tls_authority, socket_ledger, resolver)

    with pytest.raises(TransportError) as raised:
        SecureHTTPClient(retries=3, resolver=resolver).get(_url(server), target_id="local")

    assert raised.value.category is ErrorCategory.TLS
    assert len(socket_ledger.attempts) == 1
    assert socket_ledger.pool_closes == 1


def test_test_certificate_key_file_is_removed_after_context_load(tls_authority: trustme.CA) -> None:
    certificate = tls_authority.issue_cert(TEST_HOST)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    with certificate.private_key_and_cert_chain_pem.tempfile() as path:
        certificate_path = str(path)
        context.load_cert_chain(certificate_path)
        assert context.get_ca_certs() == []
    assert not Path(certificate_path).exists()


def test_changed_dns_answer_after_validation_does_not_change_actual_peer(
    monkeypatch,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(make_server_context(tls_authority))
    state = {"address": server.host, "calls": 0}

    def resolver(host: str, port: int, *, type: int = socket.SOCK_STREAM):
        assert host == TEST_HOST and port == 443 and type == socket.SOCK_STREAM
        state["calls"] += 1
        return [
            (
                socket.AF_INET if ":" not in state["address"] else socket.AF_INET6,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                (state["address"], 443)
                if ":" not in state["address"]
                else (state["address"], 443, 0, 0),
            )
        ]

    install_local_transport(monkeypatch, server, tls_authority, socket_ledger, resolver)

    def simulated_dns_rebind(_address: tuple[object, ...]) -> None:
        state["address"] = "127.0.0.2"

    socket_ledger.before_connect = simulated_dns_rebind
    result = SecureHTTPClient(retries=0, resolver=resolver).get(_url(server), target_id="local")

    assert result.body == b"local-ok"
    assert state["calls"] == 1
    assert socket_ledger.attempts[0][0][0] == server.host
    assert socket_ledger.attempts[0][1][0] == server.host
    assert server.request_paths == ["/map.xml"]


def test_mixed_dns_answers_fail_closed_before_any_socket(
    socket_ledger: SocketLedger,
) -> None:
    def mixed(_host: str, _port: int, *, type: int = socket.SOCK_STREAM):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("8.8.8.8", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 443)),
        ]

    with pytest.raises(TransportError) as raised:
        resolve_public_addresses(TEST_HOST, mixed)

    assert raised.value.category is ErrorCategory.DESTINATION
    assert socket_ledger.attempts == []


def test_production_policy_still_rejects_loopback_before_connect(
    socket_ledger: SocketLedger,
) -> None:
    client = SecureHTTPClient(retries=0, operation_timeout=1.0)

    with pytest.raises(TransportError) as raised:
        client.get("https://127.0.0.1/blocked", target_id="policy")

    assert raised.value.category is ErrorCategory.DESTINATION
    assert socket_ledger.attempts == []


def test_local_test_policy_is_exactly_scoped_to_ephemeral_server(
    monkeypatch,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(make_server_context(tls_authority))
    resolver = answer_for(server)
    install_local_transport(monkeypatch, server, tls_authority, socket_ledger, resolver)

    with pytest.raises(TransportError):
        SecureHTTPClient(retries=0, resolver=resolver).get(
            f"https://{TEST_HOST}:{server.port + 1}/outside", target_id="local"
        )
    assert socket_ledger.attempts == []


def test_ipv6_resolver_answer_shape_uses_loopback_address(
    tls_authority: trustme.CA,
    https_server_factory,
) -> None:
    try:
        server = https_server_factory(make_server_context(tls_authority), (), socket.AF_INET6)
    except OSError as error:
        pytest.skip(f"IPv6 loopback unavailable: {type(error).__name__}")
    answer = answer_for(server)(TEST_HOST, 443, type=socket.SOCK_STREAM)[0]
    address = ipaddress.ip_address(str(answer[4][0]))
    assert address.is_loopback
    assert answer[0] == socket.AF_INET6
