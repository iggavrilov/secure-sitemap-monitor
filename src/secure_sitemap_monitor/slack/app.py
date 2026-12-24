"""Flask application factory for the optional Slack slash-command adapter."""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from typing import Protocol, cast

from flask import Flask, Response, jsonify, request
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

from secure_sitemap_monitor.config import load_config
from secure_sitemap_monitor.execution import run_targets
from secure_sitemap_monitor.models import AppConfig
from secure_sitemap_monitor.reporting.models import RunReport
from secure_sitemap_monitor.slack.auth import AuthenticationError, verify_request
from secure_sitemap_monitor.slack.commands import CommandError, parse_command
from secure_sitemap_monitor.slack.config import SlackConfig
from secure_sitemap_monitor.slack.delivery import (
    DeliveryResult,
    SlackResponseDelivery,
    validate_callback_url,
)
from secure_sitemap_monitor.slack.jobs import BoundedJobRunner, JobQueueFull, JobRunnerClosed
from secure_sitemap_monitor.slack.rate_limit import RateLimiter
from secure_sitemap_monitor.slack.replay import ReplayCache, ReplayCacheFull
from secure_sitemap_monitor.slack.responses import ephemeral_text, format_report

logger = logging.getLogger(__name__)


class MonitorRunner(Protocol):
    def __call__(self, target_ids: tuple[str, ...]) -> RunReport: ...


class ResponseDelivery(Protocol):
    def deliver(self, callback_url: str, payload: dict[str, object]) -> DeliveryResult: ...


def create_app(
    *,
    slack_config: SlackConfig | None = None,
    monitor_config: AppConfig | None = None,
    monitor_runner: MonitorRunner | None = None,
    delivery: ResponseDelivery | None = None,
    jobs: BoundedJobRunner | None = None,
    clock: Callable[[], float] = time.time,
) -> Flask:
    """Create a non-serving Flask app; configuration fails closed by default."""
    settings = slack_config or SlackConfig.from_env()
    configured = monitor_config or load_config(
        os.environ.get("SITEMAP_MONITOR_CONFIG", "config/example.toml")
    )

    def default_runner(identifiers: tuple[str, ...]) -> RunReport:
        return run_targets(configured, identifiers)

    if monitor_runner is None:
        runner = cast(MonitorRunner, default_runner)
    else:
        runner = monitor_runner
    responder = delivery or SlackResponseDelivery(
        connect_timeout=settings.callback_connect_timeout_seconds,
        read_timeout=settings.callback_read_timeout_seconds,
        deadline_seconds=settings.callback_deadline_seconds,
        max_response_bytes=settings.callback_max_response_bytes,
    )
    job_runner = jobs or BoundedJobRunner(
        workers=settings.worker_count,
        capacity=settings.queue_capacity,
    )
    replay = ReplayCache(
        capacity=settings.replay_capacity,
        ttl_seconds=settings.replay_ttl_seconds,
    )
    limiter = RateLimiter(
        global_limit=settings.global_rate_limit,
        team_limit=settings.team_rate_limit,
        user_limit=settings.user_rate_limit,
        window_seconds=settings.rate_window_seconds,
        state_capacity=settings.rate_state_capacity,
    )

    app = Flask(__name__)
    app.config.update(
        MAX_CONTENT_LENGTH=settings.max_request_bytes,
        PROPAGATE_EXCEPTIONS=False,
    )
    app.extensions["sitemap_slack_jobs"] = job_runner

    @app.get("/healthz")
    def health() -> Response:
        return _json_response({"status": "ok"})

    @app.errorhandler(RequestEntityTooLarge)
    def oversized_request(_error: RequestEntityTooLarge) -> Response:
        return _json_response({"error": "request too large"}, status=413)

    @app.errorhandler(Exception)
    def safe_error(error: Exception) -> Response:
        if isinstance(error, HTTPException):
            return _json_response({"error": "request rejected"}, status=error.code or 400)
        logger.error("slack_endpoint_internal_failure")
        return _json_response({"error": "request could not be processed"}, status=500)

    @app.post("/slack/commands")
    def slash_command() -> Response:
        if request.mimetype != "application/x-www-form-urlencoded":
            return _json_response({"error": "unsupported content type"}, status=415)
        raw_body = request.get_data(cache=True, as_text=False)
        try:
            verified = verify_request(
                raw_body,
                request.headers.get("X-Slack-Request-Timestamp"),
                request.headers.get("X-Slack-Signature"),
                settings.signing_secret,
                now=clock(),
                tolerance_seconds=settings.timestamp_tolerance_seconds,
            )
        except AuthenticationError:
            return _json_response({"error": "authentication failed"}, status=401)

        form = request.form
        try:
            payload = {
                key: _one_value(form.getlist(key), key, limit, allow_empty)
                for key, limit, allow_empty in (
                    ("team_id", 64, False),
                    ("user_id", 64, False),
                    ("channel_id", 64, False),
                    ("command", 64, False),
                    ("text", 256, True),
                    ("response_url", 2048, False),
                )
            }
        except ValueError:
            return _json_response({"error": "invalid command payload"}, status=400)
        team_id = payload["team_id"]
        user_id = payload["user_id"]
        channel_id = payload["channel_id"]
        if (
            team_id not in settings.allowed_team_ids
            or user_id not in settings.allowed_user_ids
            or (settings.allowed_channel_ids and channel_id not in settings.allowed_channel_ids)
        ):
            return _json_response({"error": "not authorized"}, status=403)
        if payload["command"] != settings.command_name:
            return _json_response(ephemeral_text("Unknown command."))
        try:
            parsed = parse_command(
                payload["text"], tuple(target.identifier for target in configured.targets)
            )
        except CommandError as error:
            message = (
                "Unknown target. Use help to see available commands."
                if str(error) == "unknown target identifier"
                else str(error)
            )
            return _json_response(ephemeral_text(message))
        if parsed.action == "help":
            return _json_response(
                ephemeral_text(
                    f"Usage: {settings.command_name} [all|TARGET_ID|help]. "
                    "Target IDs must be configured; arbitrary URLs are not accepted."
                )
            )
        try:
            validate_callback_url(payload["response_url"])
        except ValueError:
            return _json_response(
                ephemeral_text("This Slack response destination is not supported.")
            )
        try:
            reserved = replay.reserve(verified.fingerprint, now=time.monotonic())
        except ReplayCacheFull:
            return _json_response(
                ephemeral_text("Request protection is at capacity. Please retry shortly.")
            )
        if not reserved:
            return _json_response(ephemeral_text("This command was already accepted."))
        if not limiter.allow(team_id, user_id, now=time.monotonic()):
            replay.release(verified.fingerprint)
            return _json_response(ephemeral_text("Rate limit reached. Please wait and try again."))

        callback_url = payload["response_url"]
        target_ids = parsed.target_ids

        def execute() -> None:
            try:
                report = runner(target_ids)
                message = format_report(report)
            except Exception:
                logger.error("slack_monitoring_job_failed")
                message = ephemeral_text("Monitoring failed. Please try again later.")
            try:
                result = responder.deliver(callback_url, message)
                if not result.delivered:
                    logger.warning(
                        "slack_response_delivery_failed",
                        extra={"delivery_code": result.code.value},
                    )
            except Exception:
                logger.error("slack_response_delivery_failed")

        try:
            job_runner.submit(execute)
        except (JobQueueFull, JobRunnerClosed):
            replay.release(verified.fingerprint)
            return _json_response(ephemeral_text("Monitoring is busy. Please try again shortly."))
        response = _json_response(
            ephemeral_text("Monitoring request accepted; results will be sent privately.")
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    return app


def _one_value(values: list[str], field_name: str, limit: int, allow_empty: bool = False) -> str:
    if len(values) != 1 or (not allow_empty and not values[0]) or len(values[0]) > limit:
        raise ValueError(f"invalid {field_name}")
    return values[0]


def _json_response(payload: dict[str, object], *, status: int = 200) -> Response:
    response = jsonify(payload)
    response.status_code = status
    response.headers["Cache-Control"] = "no-store"
    return response
