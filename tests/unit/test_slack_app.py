"""Offline Flask slash-command endpoint, authorization, and acknowledgment tests."""

from __future__ import annotations

import hashlib
import hmac
import threading
from urllib.parse import urlencode

import pytest

from secure_sitemap_monitor.config import parse_config
from secure_sitemap_monitor.demo import create_demo_report
from secure_sitemap_monitor.slack.app import create_app
from secure_sitemap_monitor.slack.config import SlackConfig, SlackConfigError
from secure_sitemap_monitor.slack.delivery import DeliveryCode, DeliveryResult
from secure_sitemap_monitor.slack.jobs import BoundedJobRunner, JobQueueFull

SECRET = "synthetic-app-signing-secret"
NOW = 1_700_000_000
CALLBACK = "https://hooks.slack.com/commands/TEXAMPLE01/12345/fakeCapability"
BASE_FIELDS = {
    "team_id": "TEXAMPLE01",
    "user_id": "UEXAMPLE01",
    "channel_id": "CEXAMPLE01",
    "command": "/sitemap-check",
    "text": "",
    "response_url": CALLBACK,
}


def _monitor_config():
    return parse_config(
        {
            "targets": [
                {
                    "id": "sample-site",
                    "name": "Sample",
                    "sitemap_url": "https://example.test/sitemap.xml",
                },
                {
                    "id": "second-site",
                    "name": "Second",
                    "sitemap_url": "https://example.org/sitemap.xml",
                },
            ]
        }
    )


def _slack_config(**changes) -> SlackConfig:
    values = {
        "signing_secret": SECRET,
        "allowed_team_ids": frozenset({"TEXAMPLE01"}),
        "allowed_user_ids": frozenset({"UEXAMPLE01"}),
        "allowed_channel_ids": frozenset({"CEXAMPLE01"}),
    }
    values.update(changes)
    return SlackConfig(**values)


class _ManualJobs:
    def __init__(self, *, fail: bool = False) -> None:
        self.items = []
        self.fail = fail

    def submit(self, job) -> None:
        if self.fail:
            raise JobQueueFull
        self.items.append(job)

    def run_next(self) -> None:
        self.items.pop(0)()


class _Delivery:
    def __init__(self) -> None:
        self.calls = []

    def deliver(self, callback_url, payload):
        self.calls.append((callback_url, payload))
        return DeliveryResult(True, DeliveryCode.DELIVERED, 200)


def _form_body(fields: dict[str, str]) -> bytes:
    return urlencode(fields).encode("ascii")


def _headers(body: bytes, timestamp: int = NOW, secret: str = SECRET) -> dict[str, str]:
    stamp = str(timestamp)
    base = b"v0:" + stamp.encode() + b":" + body
    signature = hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()
    return {
        "X-Slack-Request-Timestamp": stamp,
        "X-Slack-Signature": f"v0={signature}",
    }


def _post(
    client,
    fields=None,
    *,
    body=None,
    headers=None,
    content_type="application/x-www-form-urlencoded",
):
    raw = _form_body(fields or BASE_FIELDS) if body is None else body
    return client.post(
        "/slack/commands",
        data=raw,
        content_type=content_type,
        headers=headers or _headers(raw),
    )


def _app(*, config=None, jobs=None, delivery=None, runner=None):
    selected_jobs = jobs or _ManualJobs()
    selected_delivery = delivery or _Delivery()
    calls = []

    def monitor(target_ids: tuple[str, ...]):
        calls.append(target_ids)
        return create_demo_report()

    app = create_app(
        slack_config=config or _slack_config(),
        monitor_config=_monitor_config(),
        monitor_runner=runner or monitor,
        delivery=selected_delivery,
        jobs=selected_jobs,  # type: ignore[arg-type]
        clock=lambda: NOW,
    )
    return app, selected_jobs, selected_delivery, calls


def test_valid_request_acknowledges_before_monitoring_and_delivers_ephemerally() -> None:
    app, jobs, delivery, calls = _app()
    response = _post(app.test_client())
    assert response.status_code == 200
    assert response.json["response_type"] == "ephemeral"
    assert "accepted" in response.json["text"]
    assert response.headers["Cache-Control"] == "no-store"
    assert CALLBACK not in response.get_data(as_text=True)
    assert calls == []
    assert len(jobs.items) == 1
    jobs.run_next()
    assert calls == [("sample-site", "second-site")]
    assert len(delivery.calls) == 1
    sent_url, payload = delivery.calls[0]
    assert sent_url == CALLBACK
    assert payload["response_type"] == "ephemeral"
    assert payload["mrkdwn"] is False
    assert "Sitemap monitor: FAILED" in payload["text"]


def test_duplicate_signed_request_is_acknowledged_without_second_job() -> None:
    app, jobs, _, calls = _app()
    client = app.test_client()
    body = _form_body(BASE_FIELDS)
    assert _post(client, body=body).status_code == 200
    duplicate = _post(client, body=body)
    assert duplicate.status_code == 200
    assert "already accepted" in duplicate.json["text"]
    assert len(jobs.items) == 1
    assert calls == []


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"team_id": "TOTHER0001"}, 403),
        ({"user_id": "UOTHER0001"}, 403),
        ({"channel_id": "COTHER0001"}, 403),
        ({"command": "/other-command"}, 200),
        ({"text": "missing-site"}, 200),
        ({"text": "https://example.test"}, 200),
        ({"response_url": "https://hooks.slack.com.evil.test/commands/T/1/a"}, 200),
    ],
)
def test_identity_command_and_callback_rejections_do_not_schedule(changes, status) -> None:
    app, jobs, delivery, calls = _app()
    response = _post(app.test_client(), {**BASE_FIELDS, **changes})
    assert response.status_code == status
    assert jobs.items == []
    assert calls == []
    assert delivery.calls == []


def test_help_is_ephemeral_and_does_not_need_callback_delivery() -> None:
    app, jobs, delivery, calls = _app()
    fields = {**BASE_FIELDS, "text": "help", "response_url": "https://invalid.example/"}
    response = _post(app.test_client(), fields)
    assert response.status_code == 200
    assert "Usage:" in response.json["text"]
    assert jobs.items == [] and delivery.calls == [] and calls == []


def test_authentication_content_type_body_size_and_method_failures() -> None:
    app, jobs, _, _ = _app()
    client = app.test_client()
    body = _form_body(BASE_FIELDS)
    bad_headers = _headers(body)
    bad_headers["X-Slack-Signature"] = "v0=" + "0" * 64
    assert _post(client, body=body, headers=bad_headers).status_code == 401
    assert _post(client, body=body, content_type="application/json").status_code == 415
    assert client.get("/slack/commands").status_code == 405
    duplicate = b"team_id=TEXAMPLE01&team_id=TEXAMPLE01&" + body.split(b"&", 1)[1]
    assert _post(client, body=duplicate).status_code == 400
    assert jobs.items == []

    small_app, small_jobs, _, _ = _app(config=_slack_config(max_request_bytes=32))
    oversized_body = b"x" * 33
    assert _post(small_app.test_client(), body=oversized_body).status_code == 413
    assert small_jobs.items == []


def test_timestamp_expiry_and_rate_limit_do_not_create_jobs() -> None:
    expired_app, expired_jobs, _, _ = _app()
    body = _form_body(BASE_FIELDS)
    assert (
        _post(
            expired_app.test_client(),
            body=body,
            headers=_headers(body, timestamp=NOW - 301),
        ).status_code
        == 401
    )
    assert expired_jobs.items == []

    limited_app, limited_jobs, _, _ = _app(config=_slack_config(user_rate_limit=1))
    client = limited_app.test_client()
    assert _post(client, {**BASE_FIELDS, "text": "all"}).status_code == 200
    limited = _post(client, {**BASE_FIELDS, "text": "sample-site"})
    assert limited.status_code == 200
    assert "Rate limit" in limited.json["text"]
    assert len(limited_jobs.items) == 1


def test_queue_full_releases_replay_reservation_for_later_retry() -> None:
    app, _, _, calls = _app(jobs=_ManualJobs(fail=True))
    client = app.test_client()
    first = _post(client, {**BASE_FIELDS, "text": "all"})
    second = _post(client, {**BASE_FIELDS, "text": "all"})
    assert first.status_code == second.status_code == 200
    assert "busy" in first.json["text"]
    assert "busy" in second.json["text"]
    assert calls == []


def test_health_is_minimal_and_factory_fails_closed_without_environment(monkeypatch) -> None:
    app, _, _, _ = _app()
    health = app.test_client().get("/healthz")
    assert health.status_code == 200
    assert health.json == {"status": "ok"}
    assert SECRET not in health.get_data(as_text=True)
    monkeypatch.delenv("SLACK_SIGNING_SECRET", raising=False)
    monkeypatch.delenv("SLACK_ALLOWED_TEAM_IDS", raising=False)
    monkeypatch.delenv("SLACK_ALLOWED_USER_IDS", raising=False)
    with pytest.raises(SlackConfigError):
        create_app(
            monitor_config=_monitor_config(), monitor_runner=lambda ids: create_demo_report()
        )


def test_real_bounded_worker_does_not_block_acknowledgment() -> None:
    started = threading.Event()
    release = threading.Event()
    finished = threading.Event()

    def monitor(target_ids: tuple[str, ...]):
        started.set()
        release.wait(2)
        finished.set()
        return create_demo_report()

    jobs = BoundedJobRunner(workers=1, capacity=1)
    app, _, _, _ = _app(jobs=jobs, runner=monitor)
    try:
        response = _post(app.test_client())
        assert response.status_code == 200
        assert started.wait(1)
        assert not finished.is_set()
    finally:
        release.set()
        jobs.shutdown()
    assert finished.is_set()
