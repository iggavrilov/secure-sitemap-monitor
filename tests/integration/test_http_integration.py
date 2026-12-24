"""Real-loopback HTTP response, deadline, retry and cleanup integration tests."""

from __future__ import annotations

import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
import trustme

import secure_sitemap_monitor.http_client as http_client
from secure_sitemap_monitor.errors import ErrorCategory, TransportError
from secure_sitemap_monitor.http_client import SecureHTTPClient

from .conftest import TEST_HOST, answer_for, install_local_transport, make_server_context
from .https_server import ControlledTLSServer, ResponsePlan, SocketLedger

pytestmark = [
    pytest.mark.integration,
    pytest.mark.security,
    pytest.mark.network_local,
]


def _url(server: ControlledTLSServer, path: str = "/map.xml") -> str:
    return f"https://{TEST_HOST}:{server.port}{path}"


def _setup(
    monkeypatch,
    server: ControlledTLSServer,
    authority: trustme.CA,
    ledger: SocketLedger,
    resolver,
) -> SecureHTTPClient:
    install_local_transport(monkeypatch, server, authority, ledger, resolver)
    return SecureHTTPClient(retries=0, resolver=resolver)


def _assert_clean_connections(ledger: SocketLedger) -> None:
    assert ledger.pool_closes >= 1
    assert all(connection.fileno() == -1 for connection in ledger.sockets)


def test_response_below_exactly_at_and_above_limit(
    monkeypatch,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(
        make_server_context(tls_authority),
        (
            ResponsePlan(body=b"1234567"),
            ResponsePlan(body=b"12345678"),
            ResponsePlan(body=b"123456789"),
        ),
    )
    resolver = answer_for(server)
    client = _setup(monkeypatch, server, tls_authority, socket_ledger, resolver)
    client.max_response_bytes = 8

    assert client.get(_url(server, "/below"), target_id="local").body == b"1234567"
    assert client.get(_url(server, "/exact"), target_id="local").body == b"12345678"
    with pytest.raises(TransportError) as raised:
        client.get(_url(server, "/above"), target_id="local")

    assert raised.value.category is ErrorCategory.SIZE
    assert len(server.request_paths) == 3
    assert socket_ledger.pool_closes == 3
    assert all(connection.fileno() == -1 for connection in socket_ledger.sockets)


@pytest.mark.parametrize(
    "plan",
    [
        pytest.param(
            ResponsePlan(headers=(("Content-Length", "not-a-number"),), omit_content_length=True),
            id="malformed-length",
        ),
        pytest.param(ResponsePlan(content_length=100), id="oversized-content-length"),
    ],
)
def test_invalid_or_oversized_content_length_rejected_and_closed(
    monkeypatch,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
    plan: ResponsePlan,
) -> None:
    server = https_server_factory(make_server_context(tls_authority), (plan,))
    resolver = answer_for(server)
    client = _setup(monkeypatch, server, tls_authority, socket_ledger, resolver)
    client.max_response_bytes = 8

    with pytest.raises(TransportError) as raised:
        client.get(_url(server), target_id="local")

    assert raised.value.category is ErrorCategory.SIZE
    _assert_clean_connections(socket_ledger)


def test_missing_content_length_and_chunked_response_are_supported(
    monkeypatch,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(
        make_server_context(tls_authority),
        (
            ResponsePlan(body=b"close-delimited", omit_content_length=True),
            ResponsePlan(chunks=(b"chunk-", b"body"), chunked=True),
        ),
    )
    resolver = answer_for(server)
    client = _setup(monkeypatch, server, tls_authority, socket_ledger, resolver)

    assert client.get(_url(server, "/missing-length"), target_id="local").body == b"close-delimited"
    assert client.get(_url(server, "/chunked"), target_id="local").body == b"chunk-body"
    assert socket_ledger.pool_closes == 2
    assert all(connection.fileno() == -1 for connection in socket_ledger.sockets)


@pytest.mark.parametrize(
    ("plan", "category"),
    [
        pytest.param(
            ResponsePlan(body=b"compressed", headers=(("Content-Encoding", "gzip"),)),
            ErrorCategory.ENCODING,
            id="unsupported-content-encoding",
        ),
        pytest.param(
            ResponsePlan(body=b"short", content_length=100),
            ErrorCategory.TRANSPORT,
            id="incomplete-response-body",
        ),
        pytest.param(
            ResponsePlan(chunked=True, invalid_chunk=True),
            ErrorCategory.TRANSPORT,
            id="malformed-chunk-framing",
        ),
        pytest.param(
            ResponsePlan(chunked=True, chunks=(b"1234", b"5678")),
            ErrorCategory.SIZE,
            id="streamed-chunk-size-limit",
        ),
    ],
)
def test_stream_failures_are_classified_and_resources_closed(
    monkeypatch,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
    plan: ResponsePlan,
    category: ErrorCategory,
) -> None:
    server = https_server_factory(make_server_context(tls_authority), (plan,))
    resolver = answer_for(server)
    client = _setup(monkeypatch, server, tls_authority, socket_ledger, resolver)
    client.max_response_bytes = 128 if category is ErrorCategory.TRANSPORT else 6

    with pytest.raises(TransportError) as raised:
        client.get(_url(server), target_id="local")

    assert raised.value.category is category
    _assert_clean_connections(socket_ledger)


def test_transient_dns_failure_retries_once_and_recovers(
    monkeypatch,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(
        make_server_context(tls_authority), (ResponsePlan(body=b"recovered"),)
    )
    base_resolver = answer_for(server)
    resolver_calls = 0

    def resolver(host: str, port: int, *, type: int = socket.SOCK_STREAM):
        nonlocal resolver_calls
        resolver_calls += 1
        if resolver_calls == 1:
            raise socket.gaierror("synthetic first lookup failure")
        return base_resolver(host, port, type=type)

    install_local_transport(monkeypatch, server, tls_authority, socket_ledger, resolver)
    client = SecureHTTPClient(
        retries=1,
        resolver=resolver,
        sleep=lambda _delay: None,
        random_value=lambda: 0.0,
    )
    guarded_attempts: list[int] = []

    result = client.get(
        _url(server), target_id="local", request_guard=lambda: guarded_attempts.append(1)
    )

    assert result.body == b"recovered"
    assert result.attempts == 2
    assert resolver_calls == 2
    assert len(guarded_attempts) == 2
    assert len(socket_ledger.attempts) == 1
    assert socket_ledger.pool_closes == 2


def test_retry_count_is_bounded_and_permanent_http_failure_is_not_retried(
    monkeypatch,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(
        make_server_context(tls_authority), (ResponsePlan(status=503, body=b"failure"),)
    )
    base_resolver = answer_for(server)
    calls = 0

    def resolver(host: str, port: int, *, type: int = socket.SOCK_STREAM):
        nonlocal calls
        calls += 1
        if calls < 4:
            raise socket.gaierror("synthetic lookup failure")
        return base_resolver(host, port, type=type)

    install_local_transport(monkeypatch, server, tls_authority, socket_ledger, resolver)
    client = SecureHTTPClient(
        retries=2,
        resolver=resolver,
        sleep=lambda _delay: None,
        random_value=lambda: 0.0,
    )
    guards: list[int] = []
    with pytest.raises(TransportError) as raised:
        client.get(_url(server), target_id="local", request_guard=lambda: guards.append(1))
    assert raised.value.category is ErrorCategory.DNS
    assert calls == 3 and len(guards) == 3
    assert socket_ledger.attempts == []

    calls = 3
    result_error: TransportError | None = None
    try:
        client.get(_url(server), target_id="local")
    except TransportError as error:
        result_error = error
    assert result_error is not None and result_error.category is ErrorCategory.HTTP_STATUS
    assert calls == 4
    assert len(server.request_paths) == 1
    assert socket_ledger.pool_closes == 4


def test_redirects_follow_relative_path_and_count_each_hop(
    monkeypatch,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(
        make_server_context(tls_authority),
        (
            ResponsePlan(status=302, body=b"", headers=(("Location", "/next"),)),
            ResponsePlan(body=b"redirected"),
        ),
    )
    resolver = answer_for(server)
    client = _setup(monkeypatch, server, tls_authority, socket_ledger, resolver)
    guard: list[int] = []

    result = client.get(
        _url(server, "/start"), target_id="local", request_guard=lambda: guard.append(1)
    )

    assert result.body == b"redirected"
    assert result.attempts == 2
    assert server.request_paths == ["/start", "/next"]
    assert len(guard) == 2
    assert socket_ledger.pool_closes == 2


@pytest.mark.parametrize(
    ("plans", "max_redirects", "category", "request_count"),
    [
        pytest.param(
            (ResponsePlan(status=302, headers=(("Location", "/start"),)),),
            3,
            ErrorCategory.REDIRECT,
            1,
            id="loop",
        ),
        pytest.param(
            (
                ResponsePlan(status=302, headers=(("Location", "/one"),)),
                ResponsePlan(status=302, headers=(("Location", "/two"),)),
            ),
            1,
            ErrorCategory.REDIRECT,
            2,
            id="maximum-redirects",
        ),
        pytest.param(
            (ResponsePlan(status=302, headers=(("Location", "http://outside.test/map"),)),),
            3,
            ErrorCategory.DESTINATION,
            1,
            id="unsupported-scheme",
        ),
        pytest.param(
            (ResponsePlan(status=302, headers=(("Location", "https://127.0.0.1/map"),)),),
            3,
            ErrorCategory.DESTINATION,
            1,
            id="prohibited-redirect-destination",
        ),
    ],
)
def test_redirect_loop_limit_and_destination_policy(
    monkeypatch,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
    plans: tuple[ResponsePlan, ...],
    max_redirects: int,
    category: ErrorCategory,
    request_count: int,
) -> None:
    server = https_server_factory(make_server_context(tls_authority), plans)
    base_resolver = answer_for(server)

    def resolver(host: str, port: int, *, type: int = socket.SOCK_STREAM):
        if host == TEST_HOST:
            return base_resolver(host, port, type=type)
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 443))]

    install_local_transport(monkeypatch, server, tls_authority, socket_ledger, resolver)
    client = SecureHTTPClient(retries=0, max_redirects=max_redirects, resolver=resolver)

    with pytest.raises(TransportError) as raised:
        client.get(_url(server, "/start"), target_id="local")

    assert raised.value.category is category
    assert len(server.request_paths) == request_count
    assert socket_ledger.pool_closes >= request_count


def test_read_timeout_is_distinct_from_operation_deadline(
    monkeypatch,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
    record_property,
) -> None:
    server = https_server_factory(
        make_server_context(tls_authority), (ResponsePlan(header_delay=0.35),)
    )
    resolver = answer_for(server)
    install_local_transport(monkeypatch, server, tls_authority, socket_ledger, resolver)
    client = SecureHTTPClient(
        retries=0, connect_timeout=0.5, read_timeout=0.12, operation_timeout=1.0, resolver=resolver
    )

    started = time.monotonic()
    with pytest.raises(TransportError) as raised:
        client.get(_url(server), target_id="local")
    elapsed = time.monotonic() - started
    record_property("configured_read_timeout_seconds", 0.12)
    record_property("configured_operation_deadline_seconds", 1.0)
    record_property("observed_elapsed_seconds", round(elapsed, 3))
    assert raised.value.category is ErrorCategory.READ_TIMEOUT
    assert 0.08 <= elapsed < 0.6
    _assert_clean_connections(socket_ledger)


def test_delayed_headers_obey_overall_deadline(
    monkeypatch,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
    record_property,
) -> None:
    server = https_server_factory(
        make_server_context(tls_authority), (ResponsePlan(header_delay=0.55),)
    )
    resolver = answer_for(server)
    install_local_transport(monkeypatch, server, tls_authority, socket_ledger, resolver)
    client = SecureHTTPClient(
        retries=0, connect_timeout=0.5, read_timeout=1.0, operation_timeout=0.25, resolver=resolver
    )

    started = time.monotonic()
    with pytest.raises(TransportError) as raised:
        client.get(_url(server), target_id="local")
    elapsed = time.monotonic() - started
    record_property("configured_operation_deadline_seconds", 0.25)
    record_property("observed_elapsed_seconds", round(elapsed, 3))
    assert raised.value.category is ErrorCategory.DEADLINE
    assert 0.17 <= elapsed < 0.5


def test_slow_stream_cannot_extend_deadline_with_small_chunks(
    monkeypatch,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
    record_property,
) -> None:
    chunks = tuple(b"x" for _ in range(20))
    server = https_server_factory(
        make_server_context(tls_authority),
        (ResponsePlan(chunks=chunks, chunked=True, chunk_delay=0.03),),
    )
    resolver = answer_for(server)
    install_local_transport(monkeypatch, server, tls_authority, socket_ledger, resolver)
    client = SecureHTTPClient(
        retries=0, connect_timeout=0.5, read_timeout=1.0, operation_timeout=0.24, resolver=resolver
    )

    started = time.monotonic()
    with pytest.raises(TransportError) as raised:
        client.get(_url(server), target_id="local")
    elapsed = time.monotonic() - started
    record_property("configured_operation_deadline_seconds", 0.24)
    record_property("observed_elapsed_seconds", round(elapsed, 3))
    assert raised.value.category is ErrorCategory.DEADLINE
    assert 0.16 <= elapsed < 0.5
    _assert_clean_connections(socket_ledger)


def test_deadline_is_shared_across_retry_attempts(
    monkeypatch,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
    record_property,
) -> None:
    server = https_server_factory(
        make_server_context(tls_authority), (ResponsePlan(header_delay=0.55),)
    )
    base_resolver = answer_for(server)
    calls = 0

    def resolver(host: str, port: int, *, type: int = socket.SOCK_STREAM):
        nonlocal calls
        calls += 1
        if calls == 1:
            time.sleep(0.04)
            raise socket.gaierror("synthetic first lookup failure")
        return base_resolver(host, port, type=type)

    install_local_transport(monkeypatch, server, tls_authority, socket_ledger, resolver)
    client = SecureHTTPClient(
        retries=1,
        connect_timeout=0.3,
        read_timeout=1.0,
        operation_timeout=0.35,
        resolver=resolver,
        random_value=lambda: 0.0,
    )
    guards: list[int] = []

    started = time.monotonic()
    with pytest.raises(TransportError) as raised:
        client.get(_url(server), target_id="local", request_guard=lambda: guards.append(1))
    elapsed = time.monotonic() - started
    record_property("configured_operation_deadline_seconds", 0.35)
    record_property("configured_retry_count", 1)
    record_property("observed_elapsed_seconds", round(elapsed, 3))
    assert raised.value.category is ErrorCategory.DEADLINE
    assert calls == 2 and len(guards) == 2
    assert elapsed < 0.6
    assert socket_ledger.pool_closes == 2


def test_deadline_is_shared_across_redirect_hops(
    monkeypatch,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
    record_property,
) -> None:
    server = https_server_factory(
        make_server_context(tls_authority),
        (
            ResponsePlan(status=302, body=b"", headers=(("Location", "/next"),), header_delay=0.08),
            ResponsePlan(header_delay=0.55),
        ),
    )
    resolver = answer_for(server)
    install_local_transport(monkeypatch, server, tls_authority, socket_ledger, resolver)
    client = SecureHTTPClient(
        retries=0,
        max_redirects=2,
        connect_timeout=0.4,
        read_timeout=1.0,
        operation_timeout=0.3,
        resolver=resolver,
    )
    guards: list[int] = []

    started = time.monotonic()
    with pytest.raises(TransportError) as raised:
        client.get(
            _url(server, "/first"), target_id="local", request_guard=lambda: guards.append(1)
        )
    elapsed = time.monotonic() - started
    record_property("configured_operation_deadline_seconds", 0.3)
    record_property("redirect_hops_started", len(guards))
    record_property("observed_elapsed_seconds", round(elapsed, 3))
    assert raised.value.category is ErrorCategory.DEADLINE
    assert len(server.request_paths) == 2 and len(guards) == 2
    assert elapsed < 0.55


def test_tls_handshake_timeout_is_bounded(
    monkeypatch,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
    record_property,
) -> None:
    server = https_server_factory(
        make_server_context(tls_authority), (ResponsePlan(handshake_delay=0.45),)
    )
    resolver = answer_for(server)
    install_local_transport(monkeypatch, server, tls_authority, socket_ledger, resolver)
    client = SecureHTTPClient(
        retries=0, connect_timeout=0.12, read_timeout=0.5, operation_timeout=1.0, resolver=resolver
    )

    started = time.monotonic()
    with pytest.raises(TransportError) as raised:
        client.get(_url(server), target_id="local")
    elapsed = time.monotonic() - started
    record_property("configured_connect_timeout_seconds", 0.12)
    record_property("observed_elapsed_seconds", round(elapsed, 3))
    assert raised.value.category is ErrorCategory.CONNECT_TIMEOUT
    assert 0.08 <= elapsed < 0.45
    assert len(socket_ledger.attempts) == 1


def test_dns_deadline_and_worker_capacity_are_bounded(
    monkeypatch,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
    record_property,
) -> None:
    server = https_server_factory(make_server_context(tls_authority))
    release = threading.Event()
    started = threading.Event()
    lock = threading.Lock()
    calls = 0

    def slow_resolver(host: str, port: int, *, type: int = socket.SOCK_STREAM):
        nonlocal calls
        assert host == TEST_HOST and port == 443 and type == socket.SOCK_STREAM
        with lock:
            calls += 1
            if calls >= http_client._DNS_RESOLVER_WORKERS:
                started.set()
        release.wait(2.0)
        return answer_for(server)(host, port, type=type)

    install_local_transport(monkeypatch, server, tls_authority, socket_ledger, slow_resolver)
    clients = [
        SecureHTTPClient(
            retries=0,
            connect_timeout=0.18,
            read_timeout=0.2,
            operation_timeout=0.5,
            resolver=slow_resolver,
        )
        for _ in range(http_client._DNS_RESOLVER_WORKERS * 2)
    ]
    started_at = time.monotonic()

    def attempt(client: SecureHTTPClient) -> ErrorCategory | None:
        try:
            client.get(_url(server), target_id="local")
        except TransportError as error:
            return error.category
        return None

    try:
        with ThreadPoolExecutor(max_workers=len(clients)) as executor:
            futures = [executor.submit(attempt, client) for client in clients]
            assert started.wait(0.7)
            categories = [future.result(timeout=1.0) for future in futures]
        elapsed = time.monotonic() - started_at
    finally:
        release.set()

    record_property("configured_resolver_workers", http_client._DNS_RESOLVER_WORKERS)
    record_property("concurrent_requests", len(clients))
    record_property("resolver_calls", calls)
    record_property("observed_elapsed_seconds", round(elapsed, 3))
    assert calls == http_client._DNS_RESOLVER_WORKERS
    assert categories.count(ErrorCategory.DNS) == len(clients)
    assert elapsed < 0.8
    assert socket_ledger.attempts == []

    end = time.monotonic() + 1.0
    while time.monotonic() < end and any(
        thread.name == "sitemap-dns-resolver" for thread in threading.enumerate()
    ):
        time.sleep(0.01)
    assert not any(thread.name == "sitemap-dns-resolver" for thread in threading.enumerate())


def test_repeated_small_dns_deadlines_leave_no_worker_after_release(
    monkeypatch,
    tls_authority: trustme.CA,
    https_server_factory,
    socket_ledger: SocketLedger,
) -> None:
    server = https_server_factory(make_server_context(tls_authority))
    release = threading.Event()
    resolver_calls = 0

    def resolver(host: str, port: int, *, type: int = socket.SOCK_STREAM):
        nonlocal resolver_calls
        resolver_calls += 1
        release.wait(1.0)
        return answer_for(server)(host, port, type=type)

    install_local_transport(monkeypatch, server, tls_authority, socket_ledger, resolver)
    client = SecureHTTPClient(
        retries=0, connect_timeout=0.08, operation_timeout=0.2, resolver=resolver
    )
    started = time.monotonic()
    try:
        for _ in range(http_client._DNS_RESOLVER_WORKERS):
            with pytest.raises(TransportError) as raised:
                client.get(_url(server), target_id="local")
            assert raised.value.category is ErrorCategory.DNS
    finally:
        release.set()
    assert resolver_calls == http_client._DNS_RESOLVER_WORKERS
    assert time.monotonic() - started < 0.6
    assert socket_ledger.attempts == []

    end = time.monotonic() + 1.0
    while time.monotonic() < end and any(
        thread.name == "sitemap-dns-resolver" for thread in threading.enumerate()
    ):
        time.sleep(0.01)
    assert not any(thread.name == "sitemap-dns-resolver" for thread in threading.enumerate())
