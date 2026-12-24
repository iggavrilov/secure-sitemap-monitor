"""Safe Slack response formatting and size-bound tests."""

from __future__ import annotations

from dataclasses import replace

from secure_sitemap_monitor.demo import create_demo_report
from secure_sitemap_monitor.reporting.models import ReportSummary, RunStatus
from secure_sitemap_monitor.slack.responses import MAX_SLACK_TEXT, ephemeral_text, format_report


def test_report_response_is_ephemeral_plain_text_with_summary() -> None:
    payload = format_report(create_demo_report())
    assert payload["response_type"] == "ephemeral"
    assert payload["mrkdwn"] is False
    assert "Sitemap monitor: FAILED" in payload["text"]
    assert "Fresh: 3" in payload["text"]
    assert "Partial target results:" in payload["text"]
    assert "Synthetic demonstration data" in payload["text"]


def test_untrusted_mentions_markup_and_controls_are_inert() -> None:
    report = create_demo_report()
    modified = replace(
        report,
        targets=(replace(report.targets[0], target_id="@everyone <@U123>\n"),),
    )
    payload = format_report(modified)
    text = payload["text"]
    assert "@everyone" not in text
    assert "<@U123>" not in text
    target_line = next(line for line in text.splitlines() if "‹" in line)
    assert "‹@\u200bU123›" in target_line
    assert "\n" not in target_line
    assert payload["mrkdwn"] is False


def test_empty_result_and_large_target_sets_are_bounded() -> None:
    report = create_demo_report()
    empty = replace(
        report,
        status=RunStatus.HEALTHY,
        targets=(),
        summary=ReportSummary(*(0 for _ in range(13))),
    )
    assert "Targets: 0" in format_report(empty)["text"]
    many = replace(report, targets=report.targets * 20)
    payload = format_report(many)
    assert len(payload["text"]) <= MAX_SLACK_TEXT
    assert "Additional targets omitted" in payload["text"]


def test_ephemeral_error_text_is_bounded_and_plain() -> None:
    payload = ephemeral_text("<@here> " + "x" * 1000)
    assert payload["response_type"] == "ephemeral"
    assert payload["mrkdwn"] is False
    assert len(payload["text"]) <= 500
    assert "<@here>" not in payload["text"]
