"""Behavioral regression tests for HTTP transport failure and cleanup branches."""

from __future__ import annotations

import socket
import threading

import pytest
from urllib3.connection import HTTPSConnection
from urllib3.exceptions import (
    ConnectTimeoutError,
    MaxRetryError,
    NameResolutionError,
    ProtocolError,
    ReadTimeoutError,
    SSLError,
)

import secure_sitemap_monitor.http_client as http_client
from secure_sitemap_monitor.errors import ErrorCategory, TransportError
from secure_sitemap_monitor.http_client import SecureHTTPClient, _PinnedHTTPSConnection


def _public_answer(*_args, **_kwargs):
    return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("8.8.8.8", 443))]


def test_dns_worker_start_failure_releases_bounded_slot(monkeypatch) -> None:
    class FailedStartThread:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def start(self) -> None:
            raise RuntimeError("synthetic thread start failure")

    monkeypatch.setattr(http_client.threading, "Thread", FailedStartThread)
    with pytest.raises(TransportError) as raised:
        http_client._resolve_addresses_bounded("example.com", _public_answer, 0.1)
    assert raised.value.category is ErrorCategory.DNS

    # A successful follow-up proves the failed start returned its global slot.
    monkeypatch.undo()
    assert http_client._resolve_addresses_bounded("example.com", _public_answer, 0.5) == (
        "8.8.8.8",
    )


def test_dns_worker_timeout_returns_to_caller_and_worker_slot_recovers(monkeypatch) -> None:
    started = threading.Event()
    release = threading.Event()

    def wait_for_release(_host, _resolver):
        started.set()
        release.wait(1.0)
        return ("8.8.8.8",)

    monkeypatch.setattr(http_client, "resolve_public_addresses", wait_for_release)
    try:
        with pytest.raises(TransportError) as raised:
            http_client._resolve_addresses_bounded("example.com", _public_answer, 0.02)
        assert raised.value.category is ErrorCategory.DNS
        assert started.wait(0.5)
    finally:
        release.set()
    assert http_client._resolve_addresses_bounded("example.com", _public_answer, 0.5) == (
        "8.8.8.8",
    )


@pytest.mark.parametrize("bad_result", [None, ["8.8.8.8"], "8.8.8.8"])
def test_dns_worker_rejects_invalid_internal_address_result(monkeypatch, bad_result) -> None:
    monkeypatch.setattr(http_client, "resolve_public_addresses", lambda *_: bad_result)
    with pytest.raises(TransportError) as raised:
        http_client._resolve_addresses_bounded("example.com", _public_answer, 0.5)
    assert raised.value.category is ErrorCategory.DNS


@pytest.mark.parametrize(
    ("reason", "category"),
    [
        (TransportError(ErrorCategory.DNS, "synthetic resolver error"), ErrorCategory.DNS),
        (NameResolutionError(None, None, OSError("dns")), ErrorCategory.DNS),
        (SSLError("tls"), ErrorCategory.TLS),
        (ConnectTimeoutError(None, "host"), ErrorCategory.CONNECT_TIMEOUT),
        (ReadTimeoutError(None, None, "read"), ErrorCategory.READ_TIMEOUT),
        (ProtocolError("host", "closed"), ErrorCategory.TLS),
        (OSError("socket"), ErrorCategory.CONNECT),
    ],
)
def test_max_retry_reasons_keep_their_transport_classification(
    monkeypatch, reason: Exception, category: ErrorCategory
) -> None:
    closed: list[str] = []

    class RaisingPool:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def urlopen(self, *args, **kwargs):
            raise MaxRetryError(self, "example.com", reason)

        def close(self) -> None:
            closed.append("closed")

    monkeypatch.setattr(http_client, "_PinnedPool", RaisingPool)
    with pytest.raises(TransportError) as raised:
        SecureHTTPClient(retries=0, read_timeout=0.1)._single(
            "https://example.com/map.xml", 1.0, http_client.time.monotonic() + 1.0
        )
    assert raised.value.category is category
    assert closed == ["closed"]


def test_single_request_resets_socket_timeout_and_closes_response_and_pool(monkeypatch) -> None:
    timeouts: list[float] = []
    closed: list[str] = []

    class SocketStub:
        def settimeout(self, value: float) -> None:
            timeouts.append(value)

    class ConnectionStub:
        sock = SocketStub()

    class ResponseStub:
        status = 200
        headers = {"Content-Length": "1"}
        _connection = ConnectionStub()

        def __init__(self) -> None:
            self.chunks = [b"x", b""]

        def read1(self, amount: int, decode_content: bool = False) -> bytes:
            return self.chunks.pop(0)

        def close(self) -> None:
            closed.append("response")

    class PoolStub:
        def __init__(self, *args, **kwargs) -> None:
            self.response = ResponseStub()

        def urlopen(self, *args, **kwargs):
            return self.response

        def close(self) -> None:
            closed.append("pool")

    monkeypatch.setattr(http_client, "_PinnedPool", PoolStub)
    client = SecureHTTPClient(read_timeout=0.2, retries=0)
    body, status, _ = client._single(
        "https://example.com/map.xml", 0.5, http_client.time.monotonic() + 1.0
    )
    assert (body, status) == (b"x", 200)
    assert timeouts and all(0 < timeout <= 0.2 for timeout in timeouts)
    assert closed == ["response", "pool"]


def test_connect_timeout_conversion_covers_tls_handshake(monkeypatch) -> None:
    def timeout(_connection) -> None:
        raise TimeoutError("synthetic TLS handshake timeout")

    monkeypatch.setattr(HTTPSConnection, "connect", timeout)
    connection = _PinnedHTTPSConnection("example.com", resolver=_public_answer)
    with pytest.raises(ConnectTimeoutError):
        connection.connect()


def test_address_connection_deadline_closes_socket_that_finishes_too_late(monkeypatch) -> None:
    times = iter((0.0, 0.0, 1.0, 1.0))
    monkeypatch.setattr(http_client.time, "monotonic", lambda: next(times))

    class SocketStub:
        closed = False

        def settimeout(self, value: float) -> None:
            pass

        def close(self) -> None:
            self.closed = True

    socket_stub = SocketStub()
    monkeypatch.setattr(socket, "create_connection", lambda *args: socket_stub)
    connection = _PinnedHTTPSConnection("example.com", resolver=_public_answer, timeout=0.1)
    with pytest.raises(ConnectTimeoutError):
        connection._new_conn()
    assert socket_stub.closed is True


def test_address_connection_failure_before_deadline_is_not_misreported_as_timeout(
    monkeypatch,
) -> None:
    monkeypatch.setattr(http_client.time, "monotonic", lambda: 0.0)

    def fail(*args, **kwargs):
        raise OSError("synthetic connection refused")

    monkeypatch.setattr(socket, "create_connection", fail)
    connection = _PinnedHTTPSConnection("example.com", resolver=_public_answer, timeout=1.0)
    with pytest.raises(OSError, match="validated destination connection failed"):
        connection._new_conn()


def test_attempt_deadline_expires_before_retry_and_backoff_cannot_overrun() -> None:
    client = SecureHTTPClient(retries=1, clock=lambda: 2.0)
    with pytest.raises(TransportError) as expired:
        client._attempts("https://example.com", 0.0, 0, deadline=1.0)
    assert expired.value.category is ErrorCategory.DEADLINE

    ticks = iter((0.0, 0.95))
    slept: list[float] = []
    retrying = SecureHTTPClient(
        retries=1,
        operation_timeout=1.0,
        clock=lambda: next(ticks),
        sleep=slept.append,
        random_value=lambda: 1.0,
    )
    retrying._single = lambda *args: (_ for _ in ()).throw(
        TransportError(ErrorCategory.CONNECT, "temporary connection error")
    )
    with pytest.raises(TransportError) as backoff:
        retrying._attempts("https://example.com", 0.0, 0)
    assert backoff.value.category is ErrorCategory.DEADLINE
    assert slept == []


def test_client_constructor_rejects_negative_attempt_bounds() -> None:
    with pytest.raises(ValueError):
        SecureHTTPClient(retries=-1)
    with pytest.raises(ValueError):
        SecureHTTPClient(max_redirects=-1)
