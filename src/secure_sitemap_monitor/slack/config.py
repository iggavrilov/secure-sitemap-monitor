"""Environment-backed security settings for the optional Slack adapter."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field

_IDENTIFIER = re.compile(r"^[A-Z0-9]{2,32}$")
_COMMAND = re.compile(r"^/[a-z][a-z0-9-]{1,31}$")


class SlackConfigError(ValueError):
    """Safe configuration error that never embeds a secret value."""


def _ids(value: str, name: str, *, required: bool) -> frozenset[str]:
    values = frozenset(item.strip() for item in value.split(",") if item.strip())
    if required and not values:
        raise SlackConfigError(f"{name} must contain at least one identifier")
    if any(not _IDENTIFIER.fullmatch(item) for item in values):
        raise SlackConfigError(f"{name} contains an invalid identifier")
    return values


@dataclass(frozen=True, slots=True)
class SlackConfig:
    signing_secret: str = field(repr=False)
    allowed_team_ids: frozenset[str]
    allowed_user_ids: frozenset[str]
    allowed_channel_ids: frozenset[str] = frozenset()
    command_name: str = "/sitemap-check"
    timestamp_tolerance_seconds: int = 300
    max_request_bytes: int = 8192
    replay_capacity: int = 4096
    replay_ttl_seconds: int = 601
    global_rate_limit: int = 60
    team_rate_limit: int = 30
    user_rate_limit: int = 10
    rate_window_seconds: int = 60
    rate_state_capacity: int = 4096
    worker_count: int = 2
    queue_capacity: int = 16
    callback_connect_timeout_seconds: float = 2.0
    callback_read_timeout_seconds: float = 3.0
    callback_deadline_seconds: float = 5.0
    callback_max_response_bytes: int = 16_384

    def __post_init__(self) -> None:
        if (
            len(self.signing_secret) < 16
            or "\r" in self.signing_secret
            or "\n" in self.signing_secret
        ):
            raise SlackConfigError("SLACK_SIGNING_SECRET is missing or invalid")
        if not self.allowed_team_ids or not self.allowed_user_ids:
            raise SlackConfigError("team and user allowlists are required")
        if any(
            not _IDENTIFIER.fullmatch(identifier)
            for identifier in (
                *self.allowed_team_ids,
                *self.allowed_user_ids,
                *self.allowed_channel_ids,
            )
        ):
            raise SlackConfigError("authorization allowlist contains an invalid identifier")
        if not _COMMAND.fullmatch(self.command_name):
            raise SlackConfigError("SLACK_COMMAND_NAME is invalid")
        for key, value in (
            ("timestamp_tolerance_seconds", self.timestamp_tolerance_seconds),
            ("max_request_bytes", self.max_request_bytes),
            ("replay_capacity", self.replay_capacity),
            ("global_rate_limit", self.global_rate_limit),
            ("team_rate_limit", self.team_rate_limit),
            ("user_rate_limit", self.user_rate_limit),
            ("rate_window_seconds", self.rate_window_seconds),
            ("rate_state_capacity", self.rate_state_capacity),
            ("worker_count", self.worker_count),
            ("queue_capacity", self.queue_capacity),
            ("callback_max_response_bytes", self.callback_max_response_bytes),
        ):
            if value < 1:
                raise SlackConfigError(f"{key} must be positive")
        if self.replay_ttl_seconds <= 2 * self.timestamp_tolerance_seconds:
            raise SlackConfigError(
                "replay TTL must exceed the complete signature acceptance window"
            )
        if (
            min(
                self.callback_connect_timeout_seconds,
                self.callback_read_timeout_seconds,
                self.callback_deadline_seconds,
            )
            <= 0
        ):
            raise SlackConfigError("callback timeouts must be positive")

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> SlackConfig:
        values = os.environ if environ is None else environ
        secret = values.get("SLACK_SIGNING_SECRET", "")
        teams = _ids(
            values.get("SLACK_ALLOWED_TEAM_IDS", ""), "SLACK_ALLOWED_TEAM_IDS", required=True
        )
        users = _ids(
            values.get("SLACK_ALLOWED_USER_IDS", ""), "SLACK_ALLOWED_USER_IDS", required=True
        )
        channels = _ids(
            values.get("SLACK_ALLOWED_CHANNEL_IDS", ""), "SLACK_ALLOWED_CHANNEL_IDS", required=False
        )
        command = values.get("SLACK_COMMAND_NAME", "/sitemap-check")
        return cls(secret, teams, users, channels, command)
