"""Slack response URL allowlist and pinned HTTPS POST tests."""

from __future__ import annotations

import socket
import threading

import pytest
from urllib3.exceptions import ConnectTimeoutError, MaxRetryError, ReadTimeoutError, SSLError

from secure_sitemap_monitor.errors import ErrorCategory, TransportError
from secure_sitemap_monitor.slack.delivery import (
    DeliveryCode,
    SlackResponseDelivery,
    _PinnedPostConnection,
    validate_callback_url,
)

CALLBACK = "https://hooks.slack.com/commands/TEXAMPLE01/12345/fakeCapability"
PUBLIC_DNS = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))]


class _Response:
    def __init__(self, status: int = 200, body: bytes = b"ok", headers=None) -> None:
        self.status = status
        self.body = body
        self.headers = headers or {}
        self._connection = None
        self.closed = False

    def read(self, size: int, *, decode_content: bool = False) -> bytes:
        chunk, self.body = self.body[:size], self.body[size:]
        return chunk

    def close(self) -> None:
        self.closed = True


class _Pool:
    instances = []
    next_response = _Response()
    error = None

    def __init__(self, host: str, **kwargs) -> None:
        self.host = host
        self.kwargs = kwargs
        self.calls = []
        self.instances.append(self)

    def urlopen(self, method: str, url: str, **kwargs):
        self.calls.append((method, url, kwargs))
        if self.error is not None:
            raise self.error
        return self.next_response

    def close(self) -> None:
        pass


def _patch_pool(monkeypatch, *, status: int = 200, body: bytes = b"ok", headers=None) -> _Pool:
    _Pool.instances = []
    _Pool.next_response = _Response(status, body, headers)
    _Pool.error = None
    monkeypatch.setattr("secure_sitemap_monitor.slack.delivery._PinnedPostPool", _Pool)
    return _Pool


def test_exact_callback_policy_rejects_deceptive_destinations() -> None:
    assert validate_callback_url(CALLBACK).hostname == "hooks.slack.com"
    for value in (
        "http://hooks.slack.com/commands/T/1/a",
        "https://hooks.slack.com.evil.test/commands/T/1/a",
        "https://user@hooks.slack.com/commands/T/1/a",
        "https://hooks.slack.com:444/commands/T/1/a",
        "https://hooks.slack.com/commands/T/1/a#frag",
        "https://hooks.slack.com/commands/T/1/a?x=1",
        "https://hooks.slack.com/commands/T/../a",
        "https://hooks.slack-gov.com/commands/T/1/a",
        "https://hooks.slack.com/commands/T/1/a%2fb",
        "https://hooks.slack.com/commands/T/1/a!",
        "https://hooks.slack.com/commands/T/1/a\\b",
        "https://hooks.slack.com:invalid/commands/T/1/a",
    ):
        with pytest.raises(ValueError):
            validate_callback_url(value)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"connect_timeout": 0},
        {"read_timeout": 0},
        {"deadline_seconds": 0},
        {"max_response_bytes": 0},
        {"max_dns_workers": 0},
    ],
)
def test_delivery_rejects_nonpositive_limits(kwargs) -> None:
    with pytest.raises(ValueError):
        SlackResponseDelivery(**kwargs)


def test_callback_input_and_payload_type_errors_are_classified() -> None:
    client = SlackResponseDelivery()
    assert client.deliver(None, {"text": "x"}).code is DeliveryCode.INVALID_CALLBACK
    assert client.deliver(CALLBACK, {"text": object()}).code is DeliveryCode.INVALID_CALLBACK


def test_delivery_pins_dns_answer_and_disables_redirects(monkeypatch) -> None:
    pool = _patch_pool(monkeypatch)
    lookups = []

    def resolver(host, port, *, type):
        lookups.append((host, port, type))
        return PUBLIC_DNS

    result = SlackResponseDelivery(resolver=resolver).deliver(CALLBACK, {"text": "hello"})
    instance = pool.instances[0]
    method, url, options = instance.calls[0]
    assert result.delivered and result.code is DeliveryCode.DELIVERED
    assert lookups == [("hooks.slack.com", 443, socket.SOCK_STREAM)]
    assert instance.host == "hooks.slack.com"
    assert instance.kwargs["addresses"] == ("8.8.8.8",)
    assert instance.kwargs["cert_reqs"] == "CERT_REQUIRED"
    assert method == "POST" and url == CALLBACK
    assert options["redirect"] is False and options["retries"] is False
    assert _Pool.next_response.closed


def test_actual_connection_uses_literal_ip_and_keeps_tls_hostname(monkeypatch) -> None:
    calls = []
    marker = object()

    def connect(address, timeout, source_address):
        calls.append((address, timeout, source_address))
        return marker

    monkeypatch.setattr("secure_sitemap_monitor.slack.delivery.socket.create_connection", connect)
    connection = _PinnedPostConnection(
        "hooks.slack.com", port=443, addresses=("8.8.8.8",), timeout=1.0
    )
    assert connection._new_conn() is marker
    assert calls[0][0] == ("8.8.8.8", 443)
    assert calls[0][1] == 1.0
    assert connection.host == "hooks.slack.com"


def test_actual_connection_retries_next_validated_literal_after_socket_error(monkeypatch) -> None:
    calls = []
    marker = object()

    def connect(address, timeout, source_address):
        calls.append(address)
        if address[0] == "8.8.8.8":
            raise OSError("synthetic connect failure")
        return marker

    monkeypatch.setattr("secure_sitemap_monitor.slack.delivery.socket.create_connection", connect)
    connection = _PinnedPostConnection(
        "hooks.slack.com", port=443, addresses=("8.8.8.8", "1.1.1.1"), timeout=1.0
    )
    assert connection._new_conn() is marker
    assert calls == [("8.8.8.8", 443), ("1.1.1.1", 443)]


def test_private_dns_answer_fails_closed_before_pool_creation(monkeypatch) -> None:
    pool = _patch_pool(monkeypatch)

    def resolver(host, port, *, type):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]

    result = SlackResponseDelivery(resolver=resolver).deliver(CALLBACK, {"text": "hello"})
    assert result.code is DeliveryCode.DESTINATION_REJECTED
    assert pool.instances == []


@pytest.mark.parametrize(
    ("answers", "expected"),
    [([], DeliveryCode.DNS_FAILURE), (None, DeliveryCode.DNS_FAILURE)],
)
def test_empty_or_malformed_dns_answers_fail_closed(monkeypatch, answers, expected) -> None:
    _patch_pool(monkeypatch)
    result = SlackResponseDelivery(resolver=lambda *args, **kwargs: answers).deliver(
        CALLBACK, {"text": "hello"}
    )
    assert result.code is expected


def test_dns_transport_policy_error_is_classified(monkeypatch) -> None:
    _patch_pool(monkeypatch)

    def resolver(host, port, *, type):
        raise TransportError(ErrorCategory.DESTINATION, "blocked")

    result = SlackResponseDelivery(resolver=resolver).deliver(CALLBACK, {"text": "x"})
    assert result.code is DeliveryCode.DESTINATION_REJECTED


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (MaxRetryError(None, "hooks.slack.com", "failed"), DeliveryCode.CONNECT_FAILURE),
        (TransportError(ErrorCategory.DEADLINE, "late"), DeliveryCode.DEADLINE),
        (TransportError(ErrorCategory.TRANSPORT, "read"), DeliveryCode.READ_FAILURE),
    ],
)
def test_delivery_classifies_retry_and_transport_errors(monkeypatch, error, expected) -> None:
    pool = _patch_pool(monkeypatch)
    pool.error = error
    result = SlackResponseDelivery(resolver=lambda *args, **kwargs: PUBLIC_DNS).deliver(
        CALLBACK, {"text": "hello"}
    )
    assert result.code is expected


def test_content_length_and_deadline_are_checked(monkeypatch) -> None:
    pool = _patch_pool(monkeypatch, headers={"content-length": "not-a-number"})
    result = SlackResponseDelivery(
        resolver=lambda *args, **kwargs: PUBLIC_DNS, max_response_bytes=10
    ).deliver(CALLBACK, {"text": "hello"})
    assert result.code is DeliveryCode.RESPONSE_TOO_LARGE
    assert pool.instances[0].calls

    pool = _patch_pool(monkeypatch)
    ticks = iter((1.0, 1.0, 2.0))
    result = SlackResponseDelivery(
        resolver=lambda *args, **kwargs: PUBLIC_DNS,
        deadline_seconds=0.5,
        monotonic=lambda: next(ticks),
    ).deliver(CALLBACK, {"text": "hello"})
    assert result.code is DeliveryCode.DEADLINE
    assert pool.instances == []


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (302, DeliveryCode.REDIRECT),
        (429, DeliveryCode.RATE_LIMITED),
        (500, DeliveryCode.HTTP_ERROR),
    ],
)
def test_http_statuses_are_classified_without_retry(monkeypatch, status, expected) -> None:
    pool = _patch_pool(monkeypatch, status=status, body=b"")
    result = SlackResponseDelivery(resolver=lambda *args, **kwargs: PUBLIC_DNS).deliver(
        CALLBACK, {"text": "hello"}
    )
    assert result.code is expected
    assert len(pool.instances[0].calls) == 1


def test_invalid_payload_and_large_or_invalid_responses_are_bounded(monkeypatch) -> None:
    pool = _patch_pool(monkeypatch)
    client = SlackResponseDelivery(
        resolver=lambda *args, **kwargs: PUBLIC_DNS, max_response_bytes=1
    )
    assert client.deliver(CALLBACK, {"text": "x" * 9000}).code is DeliveryCode.RESPONSE_TOO_LARGE
    assert client.deliver(CALLBACK, {"text": float("nan")}).code is DeliveryCode.INVALID_CALLBACK
    assert pool.instances == []
    pool = _patch_pool(monkeypatch, body=b"too big")
    result = client.deliver(CALLBACK, {"text": "hello"})
    assert result.code is DeliveryCode.RESPONSE_TOO_LARGE
    assert pool.instances[0].calls[0][2]["redirect"] is False


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (SSLError("synthetic tls failure"), DeliveryCode.TLS_FAILURE),
        (ConnectTimeoutError(None, "host", "timeout"), DeliveryCode.DEADLINE),
        (ReadTimeoutError(None, "host", "timeout"), DeliveryCode.DEADLINE),
        (OSError("synthetic connect failure"), DeliveryCode.CONNECT_FAILURE),
    ],
)
def test_transport_failures_are_classified_and_not_retried(monkeypatch, error, expected) -> None:
    pool = _patch_pool(monkeypatch)
    pool.error = error
    result = SlackResponseDelivery(resolver=lambda *args, **kwargs: PUBLIC_DNS).deliver(
        CALLBACK, {"text": "hello"}
    )
    assert result.code is expected
    assert len(pool.instances[0].calls) == 1


def test_dns_failure_capacity_and_deadline_are_bounded(monkeypatch) -> None:
    _patch_pool(monkeypatch)

    def broken(host, port, *, type):
        raise OSError("synthetic dns failure")

    assert (
        SlackResponseDelivery(resolver=broken).deliver(CALLBACK, {"text": "x"}).code
        is DeliveryCode.DNS_FAILURE
    )

    release = threading.Event()
    finished = threading.Event()

    def hanging(host, port, *, type):
        release.wait(2)
        finished.set()
        return PUBLIC_DNS

    client = SlackResponseDelivery(resolver=hanging, deadline_seconds=0.03, max_dns_workers=1)
    first = client.deliver(CALLBACK, {"text": "x"})
    second = client.deliver(CALLBACK, {"text": "x"})
    assert first.code is DeliveryCode.DEADLINE
    assert second.code is DeliveryCode.DNS_CAPACITY
    release.set()
    assert finished.wait(1)
