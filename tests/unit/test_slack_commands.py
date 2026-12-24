"""Strict allowlisted Slack slash-command parsing tests."""

from __future__ import annotations

import pytest

from secure_sitemap_monitor.slack.commands import CommandError, parse_command

TARGETS = ("sample-site", "secondary_1")


def test_default_all_single_target_and_help_commands() -> None:
    assert parse_command("", TARGETS).target_ids == TARGETS
    assert parse_command("all", TARGETS).target_ids == TARGETS
    assert parse_command("sample-site", TARGETS).target_ids == ("sample-site",)
    assert parse_command("help", TARGETS).action == "help"


@pytest.mark.parametrize(
    "text",
    [
        "missing",
        "https://example.test/sitemap.xml",
        "--config file.toml",
        "sample-site extra",
        ";whoami",
        "..\\secret",
        "--help",
        "a" * 257,
        "bad\ncommand",
    ],
)
def test_unknown_or_malformed_inputs_rejected(text: str) -> None:
    with pytest.raises(CommandError):
        parse_command(text, TARGETS)
