"""Actual signed HTTP requests through the local Slack WSGI endpoint."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from threading import Lock
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pytest

from secure_sitemap_monitor.slack.app import create_app
from secure_sitemap_monitor.slack.config import SlackConfig
from secure_sitemap_monitor.slack.delivery import DeliveryCode, DeliveryResult

from .slack_server import LocalSlackHTTP

pytestmark = [pytest.mark.integration, pytest.mark.security, pytest.mark.network_local]

TEST_SIGNING_KEY = "x" * 32
NOW = int(time.time())
FIELDS = {
    "team_id": "TEXAMPLE01",
    "user_id": "UEXAMPLE01",
    "channel_id": "CEXAMPLE01",
    "command": "/sitemap-check",
    "text": "all",
    "response_url": "https://hooks.slack.com/commands/TEXAMPLE01/12345/capability",
}


class _ManualJobs:
    def __init__(self) -> None:
        self.items: list[object] = []
        self.lock = Lock()

    def submit(self, job) -> None:
        with self.lock:
            self.items.append(job)


class _Delivery:
    def __init__(self) -> None:
        self.count = 0
        self.lock = Lock()

    def deliver(self, _url: str, _payload: dict[str, object]) -> DeliveryResult:
        with self.lock:
            self.count += 1
        return DeliveryResult(True, DeliveryCode.DELIVERED, 200)


def _body(fields: dict[str, str] = FIELDS) -> bytes:
    return urlencode(fields).encode("ascii")


def _headers(
    body: bytes, *, timestamp: str | None = None, secret: str = TEST_SIGNING_KEY
) -> dict[str, str]:
    stamp = str(NOW) if timestamp is None else timestamp
    signature = hmac.new(
        secret.encode(), b"v0:" + stamp.encode() + b":" + body, hashlib.sha256
    ).hexdigest()
    return {"X-Slack-Request-Timestamp": stamp, "X-Slack-Signature": f"v0={signature}"}


def _post(
    endpoint: str,
    body: bytes,
    headers: dict[str, str] | None = None,
    *,
    content_type: str = "application/x-www-form-urlencoded",
) -> tuple[int, dict[str, object]]:
    request = Request(endpoint, data=body, headers=headers or _headers(body), method="POST")
    request.add_header("Content-Type", content_type)
    try:
        with urlopen(request, timeout=3) as response:
            return response.status, json.loads(response.read())
    except HTTPError as error:
        return error.code, json.loads(error.read())


def _running_app(*, config: SlackConfig | None = None):
    jobs, delivery = _ManualJobs(), _Delivery()
    app = create_app(
        slack_config=config
        or SlackConfig(
            TEST_SIGNING_KEY,
            frozenset({"TEXAMPLE01"}),
            frozenset({"UEXAMPLE01"}),
            frozenset({"CEXAMPLE01"}),
        ),
        monitor_config=_monitor_config(),
        monitor_runner=lambda _ids: _report(),
        delivery=delivery,
        jobs=jobs,  # type: ignore[arg-type]
        clock=lambda: NOW,
    )
    server = LocalSlackHTTP(app).start()
    return server, jobs, delivery


def _monitor_config():
    from pathlib import Path

    from secure_sitemap_monitor.config import load_config

    return load_config(Path(__file__).parents[2] / "config" / "example.toml")


def _report():
    from secure_sitemap_monitor.demo import create_demo_report

    return create_demo_report()


def test_actual_wsgi_http_accepts_signed_request_and_rejects_auth_failures(caplog) -> None:
    server, jobs, delivery = _running_app()
    try:
        body = _body()
        status, accepted = _post(server.url, body)
        assert status == 200 and "accepted" in str(accepted["text"])
        assert len(jobs.items) == 1
        checks = [
            (body, {"X-Slack-Request-Timestamp": str(NOW)}, 401),
            (body, {**_headers(body), "X-Slack-Signature": "broken"}, 401),
            (body, _headers(body, secret="wrong synthetic secret"), 401),
            (body + b"&text=changed", _headers(body), 401),
            (body, _headers(body, timestamp=str(NOW - 301)), 401),
            (body, _headers(body, timestamp="not-a-number"), 401),
            (body, _headers(body, timestamp=str(NOW + 301)), 401),
            (body, _headers(body), 415),
        ]
        for raw, headers, expected in checks:
            kind = "application/json" if expected == 415 else "application/x-www-form-urlencoded"
            assert _post(server.url, raw, headers, content_type=kind)[0] == expected
        assert len(jobs.items) == 1
        assert delivery.count == 0
        assert TEST_SIGNING_KEY not in caplog.text
        assert "syntheticCapability" not in caplog.text
    finally:
        server.close()


@pytest.mark.parametrize(
    "fields, expected",
    [
        ({**FIELDS, "team_id": "TOTHER0001"}, 403),
        ({**FIELDS, "user_id": "UOTHER0001"}, 403),
        ({**FIELDS, "channel_id": "COTHER0001"}, 403),
        ({**FIELDS, "command": "/other-command"}, 200),
        ({**FIELDS, "text": "https://127.0.0.1/"}, 200),
    ],
)
def test_actual_wsgi_http_authorization_and_command_rejections(fields, expected) -> None:
    server, jobs, delivery = _running_app()
    try:
        status, _ = _post(server.url, _body(fields))
        assert status == expected
        if (
            fields["team_id"] != FIELDS["team_id"]
            or fields["user_id"] != FIELDS["user_id"]
            or fields["channel_id"] != FIELDS["channel_id"]
        ):
            assert not jobs.items
        assert delivery.count == 0
    finally:
        server.close()


def test_actual_wsgi_http_rejects_duplicate_form_fields_and_oversized_body() -> None:
    server, jobs, _ = _running_app()
    try:
        duplicate = _body().replace(b"team_id=TEXAMPLE01", b"team_id=TEXAMPLE01&team_id=TEXAMPLE01")
        assert _post(server.url, duplicate)[1]["error"] == "invalid command payload"
        oversized = b"x" * 8193
        assert _post(server.url, oversized)[0] == 413
        assert not jobs.items
    finally:
        server.close()


@pytest.mark.parametrize(
    "text",
    [
        "missing-target",
        "https://example.com/sitemap.xml",
        "C:\\private\\config.toml",
        "all; whoami",
        "all extra",
    ],
)
def test_actual_wsgi_http_rejects_unconfigured_or_unsafe_command_text(text: str) -> None:
    server, jobs, delivery = _running_app()
    try:
        status, response = _post(server.url, _body({**FIELDS, "text": text}))
        assert status == 200
        assert "accepted" not in str(response["text"])
        assert not jobs.items and delivery.count == 0
    finally:
        server.close()


def test_actual_wsgi_http_help_is_immediate_and_form_encoding_is_checked() -> None:
    server, jobs, delivery = _running_app()
    try:
        status, response = _post(server.url, _body({**FIELDS, "text": "help"}))
        assert status == 200 and "Usage:" in str(response["text"])
        malformed = b"%ZZ"
        status, response = _post(server.url, malformed)
        assert status == 400 and response["error"] == "invalid command payload"
        assert not jobs.items and delivery.count == 0
    finally:
        server.close()


def test_actual_wsgi_http_accepts_exact_timestamp_window_boundaries() -> None:
    server, jobs, _ = _running_app()
    try:
        body = _body({**FIELDS, "channel_id": "CEXAMPLE01"})
        for stamp in (NOW - 300, NOW + 300):
            assert _post(server.url, body, _headers(body, timestamp=str(stamp)))[0] == 200
        assert len(jobs.items) == 2
    finally:
        server.close()


def test_actual_wsgi_http_fails_closed_when_replay_reservation_capacity_is_full() -> None:
    config = SlackConfig(
        TEST_SIGNING_KEY,
        frozenset({"TEXAMPLE01"}),
        frozenset({"UEXAMPLE01"}),
        frozenset({"CEXAMPLE01"}),
        replay_capacity=1,
    )
    server, jobs, _ = _running_app(config=config)
    try:
        first = _body({**FIELDS, "text": "all"})
        second = _body({**FIELDS, "text": "all"}).replace(b"text=all", b"text=%61ll")
        assert "accepted" in str(_post(server.url, first)[1]["text"])
        result = _post(server.url, second)[1]
        assert "capacity" in str(result["text"])
        assert len(jobs.items) == 1
    finally:
        server.close()


def test_local_endpoint_method_is_post_only() -> None:
    server, _, _ = _running_app()
    try:
        try:
            urlopen(server.url, timeout=3)
        except HTTPError as error:
            assert error.code == 405
        else:
            raise AssertionError("GET unexpectedly accepted")
    finally:
        server.close()
