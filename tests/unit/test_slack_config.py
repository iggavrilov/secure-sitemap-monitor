"""Optional Slack environment configuration tests."""

from __future__ import annotations

from dataclasses import replace

import pytest

from secure_sitemap_monitor.slack.config import SlackConfig, SlackConfigError

BASE_ENV = {
    "SLACK_SIGNING_SECRET": "synthetic-signing-secret",
    "SLACK_ALLOWED_TEAM_IDS": "TEXAMPLE01",
    "SLACK_ALLOWED_USER_IDS": "UEXAMPLE01",
}


def test_environment_config_parses_allowlists_and_defaults() -> None:
    config = SlackConfig.from_env(BASE_ENV)
    assert config.allowed_team_ids == frozenset({"TEXAMPLE01"})
    assert config.allowed_user_ids == frozenset({"UEXAMPLE01"})
    assert config.command_name == "/sitemap-check"
    assert config.allowed_channel_ids == frozenset()
    assert "synthetic-signing-secret" not in repr(config)


def test_optional_channel_list_and_command_name() -> None:
    config = SlackConfig.from_env(
        {
            **BASE_ENV,
            "SLACK_ALLOWED_CHANNEL_IDS": "CEXAMPLE01,CEXAMPLE02",
            "SLACK_COMMAND_NAME": "/site-watch",
        }
    )
    assert config.allowed_channel_ids == frozenset({"CEXAMPLE01", "CEXAMPLE02"})
    assert config.command_name == "/site-watch"


@pytest.mark.parametrize(
    "changes",
    [
        {"SLACK_SIGNING_SECRET": ""},
        {"SLACK_ALLOWED_TEAM_IDS": ""},
        {"SLACK_ALLOWED_USER_IDS": ""},
        {"SLACK_ALLOWED_TEAM_IDS": "team name"},
        {"SLACK_ALLOWED_USER_IDS": "U;rm"},
        {"SLACK_COMMAND_NAME": "check"},
        {"SLACK_COMMAND_NAME": "/not valid"},
    ],
)
def test_invalid_environment_fails_closed(changes: dict[str, str]) -> None:
    with pytest.raises(SlackConfigError):
        SlackConfig.from_env({**BASE_ENV, **changes})


def test_invalid_bounds_rejected() -> None:
    config = SlackConfig.from_env(BASE_ENV)
    with pytest.raises(SlackConfigError, match="replay TTL"):
        replace(config, replay_ttl_seconds=600)
    with pytest.raises(SlackConfigError, match="positive"):
        replace(config, worker_count=0)
