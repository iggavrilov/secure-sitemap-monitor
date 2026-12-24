"""Regression tests for CI quality-gate failure behavior."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tools.quality_gate import (
    GateError,
    _junit_counts,
    evaluate_coverage,
    load_coverage,
    main,
    production_modules,
)

MODULES = {"secure_sitemap_monitor.http_client", "secure_sitemap_monitor.slack.auth"}


def coverage_data(
    *, overall: float = 95.0, http: float = 94.0, auth: float = 96.0
) -> dict[str, Any]:
    return {
        "totals": {"percent_covered": overall},
        "files": {
            "src/secure_sitemap_monitor/http_client.py": {"summary": {"percent_covered": http}},
            "src\\secure_sitemap_monitor\\slack\\auth.py": {"summary": {"percent_covered": auth}},
        },
    }


def test_coverage_passes_at_exact_threshold_and_normalizes_windows_paths() -> None:
    overall, modules = evaluate_coverage(
        coverage_data(overall=90.0, http=90.0, auth=100.0), MODULES
    )
    assert overall == 90.0
    assert modules["secure_sitemap_monitor.http_client"] == 90.0


@pytest.mark.parametrize("overall", [89.99, 0.0])
def test_coverage_rejects_overall_below_threshold(overall: float) -> None:
    with pytest.raises(GateError, match="overall coverage"):
        evaluate_coverage(coverage_data(overall=overall), MODULES)


def test_coverage_rejects_a_module_below_threshold_even_when_total_passes() -> None:
    with pytest.raises(GateError, match="http_client=89.99%"):
        evaluate_coverage(coverage_data(overall=99.0, http=89.99), MODULES)


def test_coverage_rejects_missing_expected_module() -> None:
    data = coverage_data()
    del data["files"]["src\\secure_sitemap_monitor\\slack\\auth.py"]
    with pytest.raises(GateError, match="missing production modules"):
        evaluate_coverage(data, MODULES)


@pytest.mark.parametrize(
    "data",
    [
        [],
        {"totals": {}, "files": {}},
        {"totals": {"percent_covered": float("nan")}, "files": {}},
        {"totals": {"percent_covered": 95}, "files": {"module.py": []}},
    ],
)
def test_coverage_rejects_invalid_machine_data(data: Any) -> None:
    with pytest.raises(GateError):
        evaluate_coverage(data, MODULES)


def test_missing_coverage_report_fails(tmp_path: Path) -> None:
    with pytest.raises(GateError, match="is missing"):
        load_coverage(tmp_path / "missing.json", tmp_path)


def test_invalid_coverage_json_fails(tmp_path: Path) -> None:
    report = tmp_path / "coverage.json"
    report.write_text("not json", encoding="utf-8")
    with pytest.raises(GateError, match="valid coverage JSON"):
        load_coverage(report, tmp_path)


def test_junit_parser_rejects_dtd_entity_expansion(tmp_path: Path) -> None:
    report = tmp_path / "hostile-junit.xml"
    report.write_text(
        '<!DOCTYPE testsuite [<!ENTITY value "expanded">]>'
        '<testsuite tests="1"><testcase name="&value;"/></testsuite>',
        encoding="utf-8",
    )
    with pytest.raises(GateError, match="cannot read valid JUnit XML"):
        _junit_counts(report)


def test_lock_command_propagates_missing_lock_failure(tmp_path: Path) -> None:
    assert main(["lock", "--lock", str(tmp_path / "missing.lock")]) == 2


def _summary_fixtures(tmp_path: Path) -> tuple[Path, Path, Path]:
    junit = tmp_path / "junit.xml"
    junit.write_text(
        '<testsuite tests="3" failures="0" errors="0" skipped="1"></testsuite>',
        encoding="utf-8",
    )
    coverage = tmp_path / "coverage.json"
    modules = production_modules()
    report = {
        "totals": {"percent_covered": 95.0},
        "files": {
            "src/" + module.replace(".", "/") + ".py": {"summary": {"percent_covered": 95.0}}
            for module in modules
        },
    }
    coverage.write_text(json.dumps(report), encoding="utf-8")
    coverage_xml = tmp_path / "coverage.xml"
    coverage_xml.write_text("<coverage />", encoding="utf-8")
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "package.whl").write_bytes(b"wheel")
    (dist / "package.tar.gz").write_bytes(b"sdist")
    return junit, coverage, coverage_xml


def test_summary_reports_actual_test_counts_and_passes_with_required_artifacts(
    tmp_path: Path,
) -> None:
    junit, coverage, coverage_xml = _summary_fixtures(tmp_path)
    from tools.quality_gate import _result_markdown

    markdown, passed = _result_markdown(
        junit,
        coverage,
        coverage_xml,
        tmp_path / "dist",
        {"Ruff": "success", "mypy": "success", "Build": "success"},
    )
    assert passed is True
    assert "2 passed / 0 failed / 0 errors / 1 skipped of 3" in markdown


@pytest.mark.parametrize("failed_check", ["Ruff", "mypy", "Build", "pytest"])
def test_summary_propagates_failed_quality_gates(tmp_path: Path, failed_check: str) -> None:
    junit, coverage, coverage_xml = _summary_fixtures(tmp_path)
    from tools.quality_gate import _result_markdown

    markdown, passed = _result_markdown(
        junit,
        coverage,
        coverage_xml,
        tmp_path / "dist",
        {failed_check: "failure"},
    )
    assert passed is False
    assert "Overall: **FAIL**" in markdown


def test_summary_rejects_missing_required_artifacts(tmp_path: Path) -> None:
    junit, coverage, coverage_xml = _summary_fixtures(tmp_path)
    (tmp_path / "dist" / "package.whl").unlink()
    from tools.quality_gate import _result_markdown

    markdown, passed = _result_markdown(junit, coverage, coverage_xml, tmp_path / "dist", {})
    assert passed is False
    assert "wheel artifact missing" in markdown


@pytest.mark.parametrize("field", ["totals", "module"])
def test_summary_fails_if_coverage_is_below_a_required_threshold(
    tmp_path: Path, field: str
) -> None:
    junit, coverage, coverage_xml = _summary_fixtures(tmp_path)
    report = json.loads(coverage.read_text(encoding="utf-8"))
    if field == "totals":
        report["totals"]["percent_covered"] = 89.99
    else:
        key = "src/secure_sitemap_monitor/http_client.py"
        report["files"][key]["summary"]["percent_covered"] = 89.99
    coverage.write_text(json.dumps(report), encoding="utf-8")
    from tools.quality_gate import _result_markdown

    markdown, passed = _result_markdown(junit, coverage, coverage_xml, tmp_path / "dist", {})
    assert passed is False
    assert "89.99%" in markdown


@pytest.mark.parametrize("artifact", ["junit", "coverage-json", "coverage-xml", "sdist"])
def test_summary_rejects_each_missing_required_report_or_distribution(
    tmp_path: Path, artifact: str
) -> None:
    junit, coverage, coverage_xml = _summary_fixtures(tmp_path)
    dist = tmp_path / "dist"
    if artifact == "junit":
        junit.unlink()
    elif artifact == "coverage-json":
        coverage.unlink()
    elif artifact == "coverage-xml":
        coverage_xml.unlink()
    else:
        (dist / "package.tar.gz").unlink()
    from tools.quality_gate import _result_markdown

    if artifact in {"junit", "coverage-json"}:
        with pytest.raises(GateError, match="missing"):
            _result_markdown(junit, coverage, coverage_xml, dist, {})
    else:
        markdown, passed = _result_markdown(junit, coverage, coverage_xml, dist, {})
        assert passed is False
        assert "missing" in markdown


def test_summary_command_rejects_invalid_gate_parameter(tmp_path: Path) -> None:
    assert main(["summary", "--check", "not-a-pair"]) == 2
