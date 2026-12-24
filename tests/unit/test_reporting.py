"""Report rendering and safe file publication tests."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from secure_sitemap_monitor.demo import create_demo_report
from secure_sitemap_monitor.reporting import files
from secure_sitemap_monitor.reporting.console import render_console
from secure_sitemap_monitor.reporting.files import write_report
from secure_sitemap_monitor.reporting.html_report import render_html
from secure_sitemap_monitor.reporting.json_report import render_json
from secure_sitemap_monitor.reporting.models import (
    ReportDiagnostic,
    ReportSummary,
    RunStatus,
    _redact_text,
)


def test_json_report_is_stable_and_complete() -> None:
    report = create_demo_report()
    serialized = render_json(report)
    assert serialized == render_json(create_demo_report())
    decoded = json.loads(serialized)
    assert decoded["schema_version"] == "1.0"
    assert decoded["status"] == "FAILED"
    assert decoded["demonstration"] is True
    assert [target["target_id"] for target in decoded["targets"]] == sorted(
        target["target_id"] for target in decoded["targets"]
    )
    assert decoded["summary"]["target_count"] == 5
    assert "synthetic" in render_json(report).lower()


def test_console_summary_and_quiet_modes() -> None:
    report = create_demo_report()
    detailed = render_console(report)
    quiet = render_console(report, quiet=True)
    assert "synthetic demonstration data" in detailed.lower()
    assert "demo-duplicate" in detailed and "demo-failure" in detailed
    assert "FAILED: 5 target(s)" in quiet
    assert "demo-duplicate" not in quiet


def test_empty_report_rendering_handles_zero_denominators() -> None:
    report = create_demo_report()
    empty = replace(
        report,
        status=RunStatus.HEALTHY,
        targets=(),
        summary=ReportSummary(*(0 for _ in range(13))),
    )
    assert "No targets in this report" in render_html(empty)
    assert "NaN" not in render_html(empty)
    assert json.loads(render_json(empty))["targets"] == []
    assert "Targets: 0" in render_console(empty)


def test_html_is_standalone_escaped_and_script_free() -> None:
    report = create_demo_report()
    html = render_html(report)
    assert html.startswith("<!doctype html>")
    assert "<script" not in html.lower()
    assert "https://" not in html
    assert "SYNTHETIC DEMONSTRATION DATA" in html
    assert "<style>" in html and "</style>" in html
    assert "sitemap retrieval failed" in html


def test_html_escapes_dynamic_values_and_caps_diagnostics() -> None:
    report = create_demo_report()
    target = next(item for item in report.targets if item.target_id == "demo-failure")
    malicious = '<img src=x onerror="alert(1)">'
    changed_target = target.__class__(
        **{
            **{field: getattr(target, field) for field in target.__dataclass_fields__},
            "display_name": malicious,
            "diagnostics": tuple(ReportDiagnostic("<script>", malicious) for _ in range(3)),
        }
    )
    changed = report.__class__(
        **{
            **{field: getattr(report, field) for field in report.__dataclass_fields__},
            "targets": (*report.targets[:-1], changed_target),
        }
    )
    html = render_html(changed)
    assert malicious not in html
    assert "&lt;img" in html
    assert "&lt;script&gt;" in html
    assert "Showing 100 of" not in html
    limited = render_html(changed, max_diagnostics=1)
    assert "Showing 1 of" in limited


def test_report_text_redacts_url_query_and_fragment() -> None:
    value = "failed https://example.test/a?token=secret#fragment"
    assert _redact_text(value) == "failed https://example.test/a?[redacted]"


def test_write_report_is_no_overwrite_by_default_and_atomic(tmp_path: Path) -> None:
    output = tmp_path / "reports" / "report.json"
    output.parent.mkdir()
    write_report(output, "café 🥊")
    assert output.read_text(encoding="utf-8") == "café 🥊"
    with pytest.raises(FileExistsError):
        write_report(output, "second")
    assert output.read_text(encoding="utf-8") == "café 🥊"
    write_report(output, "second", overwrite=True)
    assert output.read_text(encoding="utf-8") == "second"
    assert list(output.parent.iterdir()) == [output]


def test_write_report_requires_existing_parent(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        write_report(tmp_path / "missing" / "report.html", "body")


def test_write_report_cleans_temporary_file_after_write_failure(
    monkeypatch, tmp_path: Path
) -> None:
    def fail_replace(source, destination) -> None:
        raise PermissionError("synthetic write denial")

    monkeypatch.setattr(files.os, "replace", fail_replace)
    with pytest.raises(PermissionError):
        write_report(tmp_path / "report.json", "body", overwrite=True)
    assert list(tmp_path.iterdir()) == []
