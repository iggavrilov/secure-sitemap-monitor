"""Real pinned HTTPS POST delivery to an isolated synthetic callback receiver."""

from __future__ import annotations

import ipaddress
import json
import socket

import pytest
import trustme

from secure_sitemap_monitor.slack.delivery import (
    DeliveryCode,
    SlackResponseDelivery,
    _PinnedPostConnection,
    _PinnedPostPool,
)

from .conftest import make_client_context, make_server_context
from .slack_server import LocalCallbackHTTPS

pytestmark = [pytest.mark.integration, pytest.mark.security, pytest.mark.network_local]
CALLBACK = "https://hooks.slack.com/commands/TEXAMPLE01/12345/syntheticCapability"


def _delivery(
    server: LocalCallbackHTTPS, authority: trustme.CA, *, trusted: bool = True
) -> SlackResponseDelivery:
    client_authority = authority if trusted else trustme.CA()
    tls_context = make_client_context(client_authority)

    class LocalPinnedConnection(_PinnedPostConnection):
        def _new_conn(self) -> socket.socket:
            selected = self._addresses[0]
            return socket.create_connection(
                (selected, server.port), self.timeout, self.source_address
            )

    class LocalPinnedPool(_PinnedPostPool):
        ConnectionCls = LocalPinnedConnection

        def __init__(self, host: str, **kwargs: object) -> None:
            kwargs["ssl_context"] = tls_context
            super().__init__(host, **kwargs)

    def resolver(host: str, port: int, *, type: int):
        assert host == "hooks.slack.com" and port == 443 and type == socket.SOCK_STREAM
        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                (server.server_address[0], 443),
            )
        ]

    def validate_local(address: str) -> str:
        selected = str(ipaddress.ip_address(address))
        assert selected == server.server_address[0]
        return selected

    return SlackResponseDelivery(
        resolver=resolver,
        address_validator=validate_local,
        pool_factory=LocalPinnedPool,
        deadline_seconds=1.0,
    )


def test_callback_posts_once_over_real_tls_with_hostname_and_peer_pinning(
    tls_authority: trustme.CA,
) -> None:
    context = make_server_context(tls_authority, ("hooks.slack.com",))
    receiver = LocalCallbackHTTPS(context).start()
    try:
        client = _delivery(receiver, tls_authority)
        payload = {"response_type": "ephemeral", "mrkdwn": False, "text": "synthetic result"}
        result = client.deliver(CALLBACK, payload)
        assert result == type(result)(True, DeliveryCode.DELIVERED, 200)
        assert receiver.sni_names == ["hooks.slack.com"]
        assert len(receiver.requests) == 1
        method, path, body, _ = receiver.requests[0]
        assert method == "POST" and path == "/commands/TEXAMPLE01/12345/syntheticCapability"
        assert json.loads(body) == payload
        assert receiver.server_address[0] == "127.0.0.1"
        assert len(receiver.peers) == 1 and receiver.peers[0][0] == "127.0.0.1"
    finally:
        receiver.close()


def test_callback_rejects_wrong_hostname_certificate_without_post(
    tls_authority: trustme.CA,
) -> None:
    context = make_server_context(tls_authority, ("wrong.slack.test",))
    receiver = LocalCallbackHTTPS(context).start()
    try:
        result = _delivery(receiver, tls_authority).deliver(CALLBACK, {"text": "secret"})
        assert result.code is DeliveryCode.TLS_FAILURE
        assert receiver.sni_names == ["hooks.slack.com"]
        assert receiver.requests == []
    finally:
        receiver.close()


def test_callback_rejects_untrusted_certificate_without_post(
    tls_authority: trustme.CA,
) -> None:
    context = make_server_context(tls_authority, ("hooks.slack.com",))
    receiver = LocalCallbackHTTPS(context).start()
    try:
        result = _delivery(receiver, tls_authority, trusted=False).deliver(
            CALLBACK, {"text": "secret"}
        )
        assert result.code is DeliveryCode.TLS_FAILURE
        assert receiver.requests == []
    finally:
        receiver.close()


def test_callback_response_size_and_deadline_are_bounded_on_real_socket(
    tls_authority: trustme.CA,
) -> None:
    large_context = make_server_context(tls_authority, ("hooks.slack.com",))
    large_receiver = LocalCallbackHTTPS(large_context, body=b"too large").start()
    try:
        bounded = _delivery(large_receiver, tls_authority)
        bounded.max_response_bytes = 2
        result = bounded.deliver(CALLBACK, {"text": "safe"})
        assert result.code is DeliveryCode.RESPONSE_TOO_LARGE
        assert len(large_receiver.requests) == 1
    finally:
        large_receiver.close()

    delayed_receiver = LocalCallbackHTTPS(
        make_server_context(tls_authority, ("hooks.slack.com",)), response_delay=0.2
    ).start()
    try:
        bounded = _delivery(delayed_receiver, tls_authority)
        bounded.deadline_seconds = 0.05
        bounded.read_timeout = 0.05
        result = bounded.deliver(CALLBACK, {"text": "safe"})
        assert result.code is DeliveryCode.DEADLINE
        assert len(delayed_receiver.requests) == 1
    finally:
        delayed_receiver.close()


@pytest.mark.parametrize(
    ("status", "expected"), [(302, DeliveryCode.REDIRECT), (500, DeliveryCode.HTTP_ERROR)]
)
def test_callback_http_failure_does_not_follow_or_retry(
    tls_authority: trustme.CA, status: int, expected: DeliveryCode
) -> None:
    context = make_server_context(tls_authority, ("hooks.slack.com",))
    receiver = LocalCallbackHTTPS(context, status=status).start()
    try:
        result = _delivery(receiver, tls_authority).deliver(CALLBACK, {"text": "message"})
        assert result.code is expected
        assert len(receiver.requests) == 1
    finally:
        receiver.close()
