"""Offline CLI tests."""

import json
from datetime import UTC, datetime

import pytest

from secure_sitemap_monitor.cli import EXIT_OK, main
from secure_sitemap_monitor.reporting.models import build_report


def test_cli_version(capsys) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert "0.1.0.dev0" in capsys.readouterr().out


def test_cli_help_and_invalid_format(capsys) -> None:
    with pytest.raises(SystemExit) as help_exit:
        main(["--help"])
    assert help_exit.value.code == 0
    help_text = capsys.readouterr().out
    assert "validate-config" in help_text and "run" in help_text and "demo" in help_text
    with pytest.raises(SystemExit) as format_exit:
        main(["demo", "--format", "yaml"])
    assert format_exit.value.code == 2


def test_validate_example() -> None:
    assert main(["validate-config", "--config", "config/example.toml"]) == 0


def test_invalid_and_missing_config(capsys, tmp_path) -> None:
    bad = tmp_path / "bad.toml"
    bad.write_text("[targets", encoding="utf-8")
    assert main(["validate-config", "--config", str(bad)]) == 2
    assert "Invalid configuration" in capsys.readouterr().err
    assert main(["validate-config", "--config", str(tmp_path / "missing")]) == 2


def test_cli_does_not_need_slack_or_network(monkeypatch, capsys) -> None:
    import socket

    def no_network(*args, **kwargs):
        raise AssertionError("network call attempted")

    monkeypatch.setattr(socket, "create_connection", no_network)
    assert main(["validate-config", "--config", "config/example.toml"]) == 0
    assert "valid" in capsys.readouterr().out


def test_demo_console_and_json_exit_status(capsys) -> None:
    assert main(["demo"]) == 1
    console = capsys.readouterr().out
    assert "SYNTHETIC DEMONSTRATION DATA" in console
    assert "demo-fresh" in console
    assert main(["demo", "--format", "json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["demonstration"] is True
    assert report["summary"]["target_count"] == 5


def test_demo_html_and_output_no_overwrite(capsys, tmp_path) -> None:
    output = tmp_path / "demo.html"
    assert main(["demo", "--format", "html", "--output", str(output)]) == 1
    assert '<html lang="en">' in output.read_text(encoding="utf-8")
    assert main(["demo", "--format", "html", "--output", str(output)]) == 3
    assert main(["demo", "--format", "html", "--output", str(output), "--force"]) == 1
    assert "Could not create demonstration report" in capsys.readouterr().err


def test_cli_rejects_quiet_for_non_console(capsys) -> None:
    assert main(["demo", "--format", "json", "--quiet"]) == 2
    assert "only with console" in capsys.readouterr().err


def test_cli_operational_failure_is_redacted(monkeypatch, capsys) -> None:
    def fail():
        raise RuntimeError("https://example.test/sitemap?token=secret")

    monkeypatch.setattr("secure_sitemap_monitor.cli.create_demo_report", fail)
    assert main(["demo"]) == 3
    captured = capsys.readouterr()
    assert "Operational failure" in captured.err
    assert "secret" not in captured.err


def test_cli_keyboard_interrupt_exit(monkeypatch, capsys) -> None:
    def interrupt():
        raise KeyboardInterrupt

    monkeypatch.setattr("secure_sitemap_monitor.cli.create_demo_report", interrupt)
    assert main(["demo"]) == 130
    assert "Monitoring interrupted" in capsys.readouterr().err


def test_run_command_with_offline_monitor(monkeypatch, capsys) -> None:
    logging_options = []
    monkeypatch.setattr(
        "secure_sitemap_monitor.cli.logging.basicConfig",
        lambda **kwargs: logging_options.append(kwargs),
    )

    calls = []
    healthy_report = build_report(
        (), {}, started_at=datetime(2025, 1, 1, tzinfo=UTC), run_id="offline-test"
    )
    monkeypatch.setattr(
        "secure_sitemap_monitor.cli.run_targets",
        lambda config, target_ids: calls.append(tuple(target_ids)) or healthy_report,
    )
    assert (
        main(
            [
                "run",
                "--config",
                "config/example.toml",
                "--target",
                "sample-site",
                "--log-level",
                "DEBUG",
            ]
        )
        == EXIT_OK
    )
    assert "Sitemap Monitor: HEALTHY" in capsys.readouterr().out
    assert logging_options[0]["level"] == 10
    assert calls == [("sample-site",)]


def test_run_command_selects_multiple_targets_and_orders_report(
    monkeypatch, capsys, tmp_path
) -> None:
    config_path = tmp_path / "two.toml"
    config_path.write_text(
        '[[targets]]\nid="zulu"\nname="Zulu"\n'
        'sitemap_url="https://zulu.example/sitemap.xml"\nfreshness_hours=24\n'
        '[[targets]]\nid="alpha"\nname="Alpha"\n'
        'sitemap_url="https://alpha.example/sitemap.xml"\nfreshness_hours=24\n',
        encoding="utf-8",
    )

    calls = []
    healthy_report = build_report(
        (), {}, started_at=datetime(2025, 1, 1, tzinfo=UTC), run_id="offline-test"
    )
    monkeypatch.setattr(
        "secure_sitemap_monitor.cli.run_targets",
        lambda config, target_ids: calls.append(tuple(target_ids)) or healthy_report,
    )
    assert (
        main(
            [
                "run",
                "--config",
                str(config_path),
                "--target",
                "alpha",
                "--target",
                "zulu",
                "--format",
                "json",
            ]
        )
        == EXIT_OK
    )
    targets = json.loads(capsys.readouterr().out)["targets"]
    assert targets == []
    assert calls == [("zulu", "alpha")]


def test_run_command_rejects_unknown_or_duplicate_targets(capsys) -> None:
    common = ["run", "--config", "config/example.toml"]
    assert main([*common, "--target", "missing"]) == 2
    assert "Unknown target" in capsys.readouterr().err
    assert main([*common, "--target", "sample-site", "--target", "sample-site"]) == 2
    assert "Duplicate target" in capsys.readouterr().err


def test_run_command_invalid_config_and_output_failure(monkeypatch, capsys, tmp_path) -> None:
    invalid = tmp_path / "invalid.toml"
    invalid.write_text("[broken", encoding="utf-8")
    assert main(["run", "--config", str(invalid)]) == 2
    assert "Invalid configuration" in capsys.readouterr().err

    healthy_report = build_report(
        (), {}, started_at=datetime(2025, 1, 1, tzinfo=UTC), run_id="offline-test"
    )
    monkeypatch.setattr(
        "secure_sitemap_monitor.cli.run_targets", lambda config, ids: healthy_report
    )
    assert (
        main(
            [
                "run",
                "--config",
                "config/example.toml",
                "--format",
                "json",
                "--output",
                str(tmp_path / "missing" / "report.json"),
            ]
        )
        == 3
    )
    assert "Could not write report" in capsys.readouterr().err
