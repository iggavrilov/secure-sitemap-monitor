"""Regression tests for security scanner and supply-chain evidence gates."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tools.security_gate import (
    SecurityGateError,
    evaluate_audit,
    evaluate_bandit,
    evaluate_gitleaks,
    evaluate_sbom,
    read_json,
    run_audit,
    run_gitleaks_self_test,
    sanitize_bandit,
    security_summary,
)

LOCKED = {"urllib3": "2.8.1", "pytest": "9.2.0"}


def audit_data(*, vulns: list[dict[str, str]] | None = None) -> dict[str, Any]:
    return {
        "dependencies": [
            {"name": "urllib3", "version": "2.8.1", "vulns": vulns or []},
            {"name": "pytest", "version": "9.2.0", "vulns": []},
            {
                "name": "secure-sitemap-monitor",
                "skip_reason": "Dependency not found on PyPI and could not be audited",
            },
        ],
        "fixes": [],
    }


def test_pypi_audit_accepts_exact_inventory_and_explicit_local_skip() -> None:
    result = evaluate_audit(audit_data(), LOCKED, service="pypi")
    assert result["status"] == "PASS"
    assert result["audited_locked_packages"] == 2
    assert result["skipped_packages"][0]["name"] == "secure-sitemap-monitor"


def test_osv_audit_accepts_local_package_as_audited_component() -> None:
    data = {
        "dependencies": [
            {"name": "urllib3", "version": "2.8.1", "vulns": []},
            {"name": "pytest", "version": "9.2.0", "vulns": []},
            {"name": "secure-sitemap-monitor", "version": "0.1.0.dev0", "vulns": []},
        ]
    }
    assert evaluate_audit(data, LOCKED, service="osv")["local_package_audited"]


def test_audit_reports_vulnerability_and_preserves_failure_status() -> None:
    result = evaluate_audit(
        audit_data(vulns=[{"id": "SYNTHETIC-2026-0001"}]),
        LOCKED,
        service="pypi",
        exit_code=1,
    )
    assert result["status"] == "VULNERABILITIES"
    assert result["vulnerability_count"] == 1


@pytest.mark.parametrize(
    "data",
    [
        [],
        {"dependencies": "not-an-array"},
        {"dependencies": [{"name": "urllib3", "version": "2.8.1", "vulns": "bad"}]},
    ],
)
def test_invalid_audit_shapes_fail_closed(data: Any) -> None:
    with pytest.raises(SecurityGateError):
        evaluate_audit(data, LOCKED, service="pypi")


def test_audit_rejects_missing_locked_package_and_version_drift() -> None:
    data = audit_data()
    data["dependencies"][0]["version"] = "2.8.0"
    with pytest.raises(SecurityGateError, match="version_mismatch"):
        evaluate_audit(data, LOCKED, service="pypi")


def test_audit_rejects_nonlocal_skip() -> None:
    data = audit_data()
    data["dependencies"][0] = {"name": "urllib3", "skip_reason": "service unavailable"}
    with pytest.raises(SecurityGateError, match="invalid_skips"):
        evaluate_audit(data, LOCKED, service="pypi")


def test_audit_rejects_duplicate_and_incomplete_entries() -> None:
    data = audit_data()
    data["dependencies"].append(data["dependencies"][-1])
    with pytest.raises(SecurityGateError, match="duplicate"):
        evaluate_audit(data, LOCKED, service="pypi")
    data = audit_data()
    del data["dependencies"][0]["vulns"]
    with pytest.raises(SecurityGateError, match="vulnerability list"):
        evaluate_audit(data, LOCKED, service="pypi")


def test_audit_scanner_failure_without_vulnerability_is_not_success() -> None:
    data = {
        "dependencies": [
            {"name": "urllib3", "version": "2.8.1", "vulns": []},
            {"name": "pytest", "version": "9.2.0", "vulns": []},
            {"name": "secure-sitemap-monitor", "version": "0.1.0.dev0", "vulns": []},
        ]
    }
    with pytest.raises(SecurityGateError, match="process failed"):
        evaluate_audit(data, LOCKED, service="osv", exit_code=2)


def test_audit_run_records_service_unavailability(tmp_path: Path, monkeypatch) -> None:
    lock = tmp_path / "lock.txt"
    lock.write_text("urllib3==2.8.1\npytest==9.2.0\n", encoding="utf-8")

    def unavailable(*args, **kwargs):
        return subprocess.CompletedProcess(args[0], 2, "", "ReadTimeout")

    monkeypatch.setattr("tools.security_gate.subprocess.run", unavailable)
    result = run_audit("osv", tmp_path / "reports", lock)
    assert result["status"] == "SERVICE_UNAVAILABLE"
    assert result["exit_code"] == 2
    assert (tmp_path / "reports" / "pip-audit-osv-metadata.json").is_file()


def test_audit_run_propagates_findings(tmp_path: Path, monkeypatch) -> None:
    lock = tmp_path / "lock.txt"
    lock.write_text("urllib3==2.8.1\npytest==9.2.0\n", encoding="utf-8")

    def vulnerable(arguments, **kwargs):
        output = Path(arguments[arguments.index("--output") + 1])
        output.write_text(json.dumps(audit_data(vulns=[{"id": "SYNTHETIC-1"}])), encoding="utf-8")
        return subprocess.CompletedProcess(arguments, 1, "", "")

    monkeypatch.setattr("tools.security_gate.subprocess.run", vulnerable)
    result = run_audit("pypi", tmp_path / "reports", lock)
    assert result["status"] == "VULNERABILITIES"
    assert result["vulnerability_count"] == 1
    assert result["exit_code"] == 1


def test_missing_and_invalid_audit_reports_fail_closed(tmp_path: Path) -> None:
    with pytest.raises(SecurityGateError, match="missing"):
        read_json(tmp_path / "missing.json", "OSV audit")
    invalid = tmp_path / "invalid.json"
    invalid.write_text("not json", encoding="utf-8")
    with pytest.raises(SecurityGateError, match="valid OSV audit JSON"):
        read_json(invalid, "OSV audit")


def test_gitleaks_clean_and_findings_are_distinguished() -> None:
    assert evaluate_gitleaks([]) == {"status": "PASS", "findings": 0}
    result = evaluate_gitleaks([{"RuleID": "test-rule", "File": "fixture.txt"}])
    assert result == {"status": "FINDINGS", "findings": 1}


def test_bandit_report_requires_medium_severity_and_confidence() -> None:
    assert evaluate_bandit({"results": []})["status"] == "PASS"
    result = evaluate_bandit(
        {
            "results": [
                {
                    "test_id": "B999",
                    "issue_severity": "MEDIUM",
                    "issue_confidence": "HIGH",
                    "filename": "src/example.py",
                    "line_number": 4,
                    "issue_text": "controlled finding",
                }
            ]
        }
    )
    assert result["status"] == "FINDINGS"
    assert result["findings"][0]["test_id"] == "B999"


def test_bandit_export_removes_source_excerpts(tmp_path: Path) -> None:
    source = tmp_path / "raw.json"
    source.write_text(
        json.dumps(
            {
                "results": [
                    {
                        "test_id": "B999",
                        "issue_severity": "MEDIUM",
                        "issue_confidence": "HIGH",
                        "filename": "example.py",
                        "line_number": 4,
                        "issue_text": "finding",
                        "code": "private excerpt",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    output, human = tmp_path / "safe.json", tmp_path / "safe.txt"
    sanitize_bandit(source, output, human)
    assert "private excerpt" not in output.read_text(encoding="utf-8")
    assert "private excerpt" not in human.read_text(encoding="utf-8")
    assert "B999" in human.read_text(encoding="utf-8")


def test_sbom_requires_application_and_every_exact_lock_component() -> None:
    data = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "metadata": {
            "component": {
                "type": "application",
                "name": "secure-sitemap-monitor",
                "version": "0.1.0.dev0",
            }
        },
        "components": [
            {"type": "library", "name": "urllib3", "version": "2.8.1"},
            {"type": "library", "name": "pytest", "version": "9.2.0"},
        ],
    }
    result = evaluate_sbom(data, LOCKED)
    assert result["status"] == "PASS"
    data["components"].pop()
    with pytest.raises(SecurityGateError, match="missing"):
        evaluate_sbom(data, LOCKED)


def test_gitleaks_self_test_rejects_missing_scanner_report(tmp_path: Path, monkeypatch) -> None:
    executable = tmp_path / "scanner.exe"
    executable.write_bytes(b"fixture")

    def no_report(*args, **kwargs):
        return subprocess.CompletedProcess(args[0], 0, "", "")

    monkeypatch.setattr("tools.security_gate.subprocess.run", no_report)
    with pytest.raises(SecurityGateError, match="did not create"):
        run_gitleaks_self_test(executable)


def test_gitleaks_self_test_rejects_execution_failure(tmp_path: Path, monkeypatch) -> None:
    executable = tmp_path / "scanner.exe"
    executable.write_bytes(b"fixture")

    def cannot_run(*args, **kwargs):
        raise OSError("synthetic execution error")

    monkeypatch.setattr("tools.security_gate.subprocess.run", cannot_run)
    with pytest.raises(SecurityGateError, match="failed to execute"):
        run_gitleaks_self_test(executable)


def test_security_summary_uses_actual_reports_and_step_outcomes(tmp_path: Path) -> None:
    reports = {
        "gitleaks": [],
        "pypi": audit_data(),
        "osv": {
            "dependencies": [
                {"name": "urllib3", "version": "2.8.1", "vulns": []},
                {"name": "pytest", "version": "9.2.0", "vulns": []},
                {"name": "secure-sitemap-monitor", "version": "0.1.0.dev0", "vulns": []},
            ]
        },
        "bandit": {"results": []},
        "sbom": {
            "bomFormat": "CycloneDX",
            "specVersion": "1.6",
            "metadata": {
                "component": {
                    "name": "secure-sitemap-monitor",
                    "version": "0.1.0.dev0",
                }
            },
            "components": [
                {"name": "urllib3", "version": "2.8.1"},
                {"name": "pytest", "version": "9.2.0"},
            ],
        },
    }
    paths: dict[str, Path] = {}
    for name, value in reports.items():
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(value), encoding="utf-8")
        paths[name] = path

    lock = tmp_path / "lock.txt"
    lock.write_text("urllib3==2.8.1\npytest==9.2.0\n", encoding="utf-8")
    summary, passed = security_summary(
        lock_path=lock,
        gitleaks_path=paths["gitleaks"],
        tracked_gitleaks_path=paths["gitleaks"],
        pypi_path=paths["pypi"],
        osv_path=paths["osv"],
        bandit_path=paths["bandit"],
        sbom_path=paths["sbom"],
        checks={"Gitleaks": "success", "pypi audit": "success", "osv audit": "success"},
    )
    assert passed
    assert "Overall: **PASS**" in summary


def test_security_summary_marks_missing_output_and_failed_step(tmp_path: Path) -> None:
    lock = tmp_path / "lock.txt"
    lock.write_text("urllib3==2.8.1\npytest==9.2.0\n", encoding="utf-8")
    clean = tmp_path / "clean.json"
    clean.write_text("[]", encoding="utf-8")
    summary, passed = security_summary(
        lock_path=lock,
        gitleaks_path=clean,
        tracked_gitleaks_path=clean,
        pypi_path=tmp_path / "missing-pypi.json",
        osv_path=tmp_path / "missing-osv.json",
        bandit_path=tmp_path / "missing-bandit.json",
        sbom_path=tmp_path / "missing-sbom.json",
        checks={"PyPI audit": "failure"},
    )
    assert not passed
    assert "INCOMPLETE" in summary
    assert "Overall: **FAIL**" in summary
