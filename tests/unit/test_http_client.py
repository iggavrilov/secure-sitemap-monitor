"""Deterministic offline transport tests using synthetic pool responses."""

import socket

import pytest
from urllib3.exceptions import (
    ConnectTimeoutError,
    MaxRetryError,
    NameResolutionError,
    ReadTimeoutError,
    SSLError,
)

import secure_sitemap_monitor.http_client as module
from secure_sitemap_monitor.errors import ErrorCategory, TransportError
from secure_sitemap_monitor.http_client import SecureHTTPClient, _PinnedHTTPSConnection


class FakeResponse:
    def __init__(self, status=200, body=b"abc", headers=None):
        self.status = status
        self.headers = headers or {"Content-Type": "application/xml"}
        self.chunks = [body, b""]
        self.closed = False

    def read(self, amount, decode_content=False):
        chunk = self.chunks.pop(0)
        if len(chunk) > amount:
            self.chunks.insert(0, chunk[amount:])
            return chunk[:amount]
        return chunk

    def close(self):
        self.closed = True


class FakePool:
    response = FakeResponse()
    last = None

    def __init__(self, *args, **kwargs):
        FakePool.last = self

    def urlopen(self, *args, **kwargs):
        return FakePool.response

    def close(self):
        pass


@pytest.fixture(autouse=True)
def fake_pool(monkeypatch):
    monkeypatch.setattr(module, "_PinnedPool", FakePool)
    FakePool.response = FakeResponse()


def test_success_result_and_safe_headers() -> None:
    result = SecureHTTPClient(resolver=lambda *a, **k: []).get(
        "https://example.com/map.xml", target_id="demo"
    )
    assert result.body == b"abc"
    assert result.status == 200
    assert result.target_id == "demo"
    assert result.attempts == 1


def test_http_status_failure() -> None:
    FakePool.response = FakeResponse(status=503)
    with pytest.raises(TransportError) as error:
        SecureHTTPClient(retries=0).get("https://example.com", target_id="demo")
    assert error.value.category is ErrorCategory.HTTP_STATUS


@pytest.mark.parametrize(
    "headers,category",
    [
        ({"content-length": "6"}, ErrorCategory.SIZE),
        ({"content-length": "bad"}, ErrorCategory.SIZE),
        ({"content-encoding": "gzip"}, ErrorCategory.ENCODING),
    ],
)
def test_declared_size_and_encoding_rejected(headers, category) -> None:
    FakePool.response = FakeResponse(headers=headers)
    with pytest.raises(TransportError) as error:
        SecureHTTPClient(max_response_bytes=5).get("https://example.com", target_id="demo")
    assert error.value.category is category
    assert FakePool.response.closed


def test_actual_stream_limit_and_missing_length() -> None:
    FakePool.response = FakeResponse(body=b"123456", headers={})
    with pytest.raises(TransportError) as error:
        SecureHTTPClient(max_response_bytes=5).get("https://example.com", target_id="demo")
    assert error.value.category is ErrorCategory.SIZE


def test_exact_size_and_missing_content_type() -> None:
    FakePool.response = FakeResponse(body=b"12345", headers={"content-length": "5"})
    result = SecureHTTPClient(max_response_bytes=5).get("https://example.com", target_id="demo")
    assert result.body == b"12345"
    assert result.content_type is None


def test_redirect_is_validated_and_bounded() -> None:
    FakePool.response = FakeResponse(status=302, headers={"location": "http://127.0.0.1/x"})
    with pytest.raises(TransportError) as error:
        SecureHTTPClient(retries=0).get("https://example.com", target_id="demo")
    assert error.value.category is ErrorCategory.DESTINATION


def test_relative_https_redirect_followed(monkeypatch) -> None:
    calls = iter(
        [FakeResponse(status=302, headers={"location": "/next"}), FakeResponse(body=b"ok")]
    )
    FakePool.response = next(calls)

    def response_on_call(*args, **kwargs):
        return next(calls, FakeResponse(body=b"ok"))

    monkeypatch.setattr(FakePool, "urlopen", response_on_call)
    result = SecureHTTPClient(retries=0).get("https://example.com/start", target_id="demo")
    assert result.body == b"ok"


def test_request_guard_counts_redirect_hop(monkeypatch) -> None:
    responses = [
        FakeResponse(status=302, headers={"location": "/next"}),
        FakeResponse(body=b"done"),
    ]
    monkeypatch.setattr(FakePool, "urlopen", lambda *args, **kwargs: responses.pop(0))
    guarded = []
    result = SecureHTTPClient(retries=0).get(
        "https://example.com/start", target_id="demo", request_guard=lambda: guarded.append(1)
    )
    assert result.body == b"done"
    assert len(guarded) == 2


@pytest.mark.parametrize("location", ["/start", "https://example.net/next"])
def test_redirect_loop_detected(monkeypatch, location: str) -> None:
    responses = [
        FakeResponse(status=302, headers={"location": location}),
        FakeResponse(status=302, headers={"location": "https://example.com/start"}),
    ]

    def response_on_call(*args, **kwargs):
        return responses.pop(0)

    monkeypatch.setattr(FakePool, "urlopen", response_on_call)
    with pytest.raises(TransportError) as error:
        SecureHTTPClient(retries=0).get("https://example.com/start", target_id="demo")
    assert error.value.category is ErrorCategory.REDIRECT


def test_redirect_missing_location_and_limit() -> None:
    FakePool.response = FakeResponse(status=302, headers={})
    with pytest.raises(TransportError) as error:
        SecureHTTPClient(retries=0).get("https://example.com", target_id="demo")
    assert error.value.category is ErrorCategory.REDIRECT


@pytest.mark.parametrize(
    "exception,category",
    [
        (NameResolutionError(None, None, OSError()), ErrorCategory.DNS),
        (SSLError("tls"), ErrorCategory.TLS),
        (ConnectTimeoutError(None, "timeout"), ErrorCategory.CONNECT_TIMEOUT),
        (ReadTimeoutError(None, None, "timeout"), ErrorCategory.READ_TIMEOUT),
        (MaxRetryError(None, "example.com", "failed"), ErrorCategory.CONNECT),
        (OSError("socket"), ErrorCategory.CONNECT),
    ],
)
def test_transport_exceptions_are_classified(monkeypatch, exception, category) -> None:
    def fail(*args, **kwargs):
        raise exception

    monkeypatch.setattr(FakePool, "urlopen", fail)
    with pytest.raises(TransportError) as error:
        SecureHTTPClient(retries=0).get("https://example.com", target_id="demo")
    assert error.value.category is category


def test_deadline_during_stream(monkeypatch) -> None:
    ticks = iter([2.0])
    client = SecureHTTPClient(operation_timeout=1, retries=0, clock=lambda: next(ticks))
    with pytest.raises(TransportError) as error:
        client._single("https://example.com", 1.0, 1.0)
    assert error.value.category is ErrorCategory.DEADLINE


def test_retry_only_transient_and_backoff_injected() -> None:
    sleeps = []
    client = SecureHTTPClient(retries=1, sleep=sleeps.append, random_value=lambda: 0)
    calls = 0

    def transient(url, remaining, deadline):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise TransportError(ErrorCategory.CONNECT, "connection failed")
        return b"ok", 200, {}

    client._single = transient
    body, status, _, attempts = client._attempts("https://example.com", client.clock(), 0)
    assert (body, status, attempts, len(sleeps)) == (b"ok", 200, 2, 1)


def test_request_guard_counts_each_retry_attempt() -> None:
    client = SecureHTTPClient(retries=1, sleep=lambda _: None)
    calls = 0

    def transient(url, remaining, deadline):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise TransportError(ErrorCategory.CONNECT, "connection failed")
        return b"ok", 200, {}

    client._single = transient
    guarded = []
    client._attempts(
        "https://example.com", client.clock(), 0, request_guard=lambda: guarded.append(1)
    )
    assert len(guarded) == 2


def test_security_error_is_not_retried() -> None:
    client = SecureHTTPClient(retries=4, sleep=lambda _: pytest.fail("slept"))
    client._single = lambda *args: (_ for _ in ()).throw(
        TransportError(ErrorCategory.TLS, "tls failed")
    )
    with pytest.raises(TransportError) as error:
        client._attempts("https://example.com", client.clock(), 0)
    assert error.value.category is ErrorCategory.TLS


def test_deadline_expires_before_request() -> None:
    client = SecureHTTPClient(operation_timeout=1, retries=0, clock=lambda: 2.0)
    with pytest.raises(TransportError) as error:
        client._single("https://example.com", 1.0, 1.0)
    assert error.value.category is ErrorCategory.DEADLINE


def test_connection_uses_validated_literal_and_keeps_hostname(monkeypatch) -> None:
    connected = []

    class SocketStub:
        timeout: float | None = None

        def settimeout(self, value: float) -> None:
            self.timeout = value

        def close(self) -> None:
            pass

    monkeypatch.setattr(
        socket,
        "create_connection",
        lambda address, *args: connected.append(address) or SocketStub(),
    )

    def resolver(*args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))]

    connection = _PinnedHTTPSConnection("example.com", resolver=resolver)
    connection.connect = lambda: None
    sock = connection._new_conn()
    assert sock is not None
    assert connected == [("8.8.8.8", 443)]
    assert connection.host == "example.com"
    assert connection.assert_hostname is None


def test_constructor_bounds() -> None:
    with pytest.raises(ValueError):
        SecureHTTPClient(read_timeout=0)
