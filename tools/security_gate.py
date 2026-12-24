"""Fail-closed parsers and summaries for the Phase 06 security workflow."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import tomllib
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
LOCAL_NAME = "secure-sitemap-monitor"
LOCAL_VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
    "version"
]
DEFAULT_LOCK = ROOT / "requirements-dev.lock"


class SecurityGateError(ValueError):
    """Security evidence is missing, malformed, or does not match the lock."""


def normalize_name(value: str) -> str:
    return re.sub(r"[-_.]+", "-", value).lower()


def locked_packages(path: Path = DEFAULT_LOCK) -> dict[str, str]:
    if not path.is_file():
        raise SecurityGateError(f"dependency lock is missing: {path}")
    result: dict[str, str] = {}
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)==([^\s;]+)", line)
        if match is None:
            raise SecurityGateError(f"lock line {line_number} is not an exact name==version pin")
        name = normalize_name(match.group(1))
        if name in result:
            raise SecurityGateError(f"duplicate locked package: {name}")
        result[name] = match.group(2)
    if not result:
        raise SecurityGateError("dependency lock contains no packages")
    return result


def read_json(path: Path, label: str) -> Any:
    if not path.is_file():
        raise SecurityGateError(f"required {label} output is missing: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SecurityGateError(f"cannot read valid {label} JSON at {path}: {exc}") from exc


def evaluate_audit(
    data: Any,
    locked: Mapping[str, str],
    *,
    service: str,
    exit_code: int = 0,
    local_name: str = LOCAL_NAME,
) -> dict[str, Any]:
    if service not in {"pypi", "osv"}:
        raise SecurityGateError(f"unsupported vulnerability service: {service}")
    if not isinstance(data, Mapping) or not isinstance(data.get("dependencies"), list):
        raise SecurityGateError("audit JSON must contain a dependencies array")

    audited: dict[str, str] = {}
    seen: set[str] = set()
    skipped: list[dict[str, str]] = []
    findings: list[dict[str, str]] = []
    for dependency in data["dependencies"]:
        if not isinstance(dependency, Mapping) or not isinstance(dependency.get("name"), str):
            raise SecurityGateError("audit dependency entries must contain a package name")
        name = normalize_name(dependency["name"])
        if not name or name in seen:
            raise SecurityGateError(f"invalid or duplicate audit package: {name}")
        seen.add(name)
        version = dependency.get("version")
        if version is None:
            reason = dependency.get("skip_reason")
            if not isinstance(reason, str) or not reason.strip():
                raise SecurityGateError(f"audit skip for {name} has no reason")
            skipped.append({"name": name, "reason": reason.strip()})
            continue
        if not isinstance(version, str) or name in audited:
            raise SecurityGateError(f"invalid or duplicate audited package: {name}")
        audited[name] = version
        vulnerabilities = dependency.get("vulns")
        if not isinstance(vulnerabilities, list):
            raise SecurityGateError(f"vulnerability list is invalid for {name}")
        for vulnerability in vulnerabilities:
            if not isinstance(vulnerability, Mapping):
                raise SecurityGateError(f"vulnerability entry is invalid for {name}")
            identifier = vulnerability.get("id")
            if not isinstance(identifier, str) or not identifier.strip():
                raise SecurityGateError(f"vulnerability identifier is missing for {name}")
            findings.append({"name": name, "version": version, "id": identifier.strip()})

    expected = set(locked)
    actual = set(audited) & expected
    missing = sorted(expected - actual)
    mismatched = {
        name: {"locked": locked[name], "audited": audited[name]}
        for name in sorted(expected & audited.keys())
        if locked[name] != audited[name]
    }
    unexpected = sorted(set(audited) - expected - {normalize_name(local_name)})
    invalid_skips = [
        item
        for item in skipped
        if item["name"] != normalize_name(local_name)
        or service != "pypi"
        or "not found on pypi" not in item["reason"].lower()
    ]
    local_audited = audited.get(normalize_name(local_name))
    if local_audited and local_audited != LOCAL_VERSION:
        raise SecurityGateError("audited local project version does not match pyproject.toml")
    local_skipped = any(item["name"] == normalize_name(local_name) for item in skipped)
    if missing or mismatched or unexpected or invalid_skips:
        raise SecurityGateError(
            "audit inventory mismatch: "
            f"missing={missing}, version_mismatch={mismatched}, "
            f"unexpected={unexpected}, invalid_skips={invalid_skips}"
        )
    if service == "pypi" and not local_skipped:
        raise SecurityGateError("PyPI audit must explicitly skip the unpublished editable project")
    if service == "osv" and not (local_audited or local_skipped):
        raise SecurityGateError("OSV audit does not account for the local project")
    if exit_code != 0 and not findings:
        raise SecurityGateError(f"{service} audit process failed with exit code {exit_code}")

    return {
        "service": service,
        "status": "VULNERABILITIES" if findings else "PASS",
        "locked_packages": len(locked),
        "audited_locked_packages": len(actual),
        "local_package_audited": bool(local_audited),
        "skipped_packages": skipped,
        "vulnerability_count": len(findings),
        "vulnerabilities": findings,
        "exit_code": exit_code,
    }


def evaluate_gitleaks(data: Any) -> dict[str, Any]:
    if not isinstance(data, list):
        raise SecurityGateError("Gitleaks JSON must be an array")
    for finding in data:
        if not isinstance(finding, Mapping):
            raise SecurityGateError("Gitleaks finding entries must be objects")
        if not isinstance(finding.get("RuleID"), str) or not isinstance(finding.get("File"), str):
            raise SecurityGateError("Gitleaks finding is missing rule or file metadata")
    return {"status": "PASS" if not data else "FINDINGS", "findings": len(data)}


def run_audit(service: str, output_dir: Path, lock_path: Path = DEFAULT_LOCK) -> dict[str, Any]:
    if service not in {"pypi", "osv"}:
        raise SecurityGateError(f"unsupported vulnerability service: {service}")
    output_dir.mkdir(parents=True, exist_ok=True)
    report = output_dir / f"pip-audit-{service}.json"
    metadata = output_dir / f"pip-audit-{service}-metadata.json"
    report.unlink(missing_ok=True)
    try:
        tool_version = version("pip-audit")
    except PackageNotFoundError as exc:
        raise SecurityGateError("pip-audit is not installed") from exc
    started = datetime.now(UTC)
    clock = time.monotonic()
    record: dict[str, Any] = {
        "service": service,
        "tool": "pip-audit",
        "tool_version": tool_version,
        "started_utc": started.isoformat(),
        "exit_code": None,
        "status": "EXECUTION_FAILURE",
    }
    command = [
        sys.executable,
        "-m",
        "pip_audit",
        "--local",
        "--vulnerability-service",
        service,
        "--format",
        "json",
        "--output",
        str(report),
    ]
    try:
        process = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )
        record["exit_code"] = process.returncode
        error_text = (process.stderr + process.stdout).lower()
        try:
            result = evaluate_audit(
                read_json(report, f"{service} audit"),
                locked_packages(lock_path),
                service=service,
                exit_code=process.returncode,
            )
            record.update(result)
        except SecurityGateError as exc:
            network_terms = (
                "connectionerror",
                "connecttimeout",
                "readtimeout",
                "max retries",
                "503",
            )
            record["status"] = (
                "SERVICE_UNAVAILABLE"
                if any(term in error_text for term in network_terms)
                else "EXECUTION_FAILURE"
            )
            record["reason"] = str(exc)
    except (OSError, subprocess.TimeoutExpired) as exc:
        record["reason"] = type(exc).__name__
    record["finished_utc"] = datetime.now(UTC).isoformat()
    record["duration_seconds"] = round(time.monotonic() - clock, 3)
    metadata.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return record


def run_gitleaks_self_test(executable: Path) -> dict[str, int]:
    if not executable.is_file():
        raise SecurityGateError(f"Gitleaks executable is missing: {executable}")
    synthetic = "AKIA" + "0123456789ABCDEF"
    with tempfile.TemporaryDirectory(prefix="phase063-gitleaks-") as temporary:
        root = Path(temporary)
        clean_dir = root / "clean"
        secret_dir = root / "synthetic-secret"
        clean_dir.mkdir()
        secret_dir.mkdir()
        (clean_dir / "sample.txt").write_text("controlled clean fixture\n", encoding="utf-8")
        (secret_dir / "sample.txt").write_text(f"token={synthetic}\n", encoding="utf-8")
        clean_report = root / "clean.json"
        secret_report = root / "finding.json"

        def scan(source: Path, output: Path) -> tuple[int, Any, str]:
            try:
                result = subprocess.run(
                    [
                        str(executable),
                        "dir",
                        str(source),
                        "--no-banner",
                        "--redact=100",
                        "--report-format",
                        "json",
                        "--report-path",
                        str(output),
                    ],
                    check=False,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
            except OSError as exc:
                raise SecurityGateError(f"Gitleaks failed to execute: {exc}") from exc
            if not output.is_file():
                raise SecurityGateError("Gitleaks did not create its required JSON report")
            return result.returncode, read_json(output, "Gitleaks"), result.stdout + result.stderr

        clean_code, clean_data, clean_text = scan(clean_dir, clean_report)
        if clean_code != 0 or evaluate_gitleaks(clean_data)["findings"] != 0:
            raise SecurityGateError("Gitleaks clean-fixture self-test did not pass")
        secret_code, secret_data, secret_text = scan(secret_dir, secret_report)
        secret_result = evaluate_gitleaks(secret_data)
        serialized = secret_report.read_text(encoding="utf-8") + secret_text
        if secret_code != 1 or secret_result["findings"] < 1:
            raise SecurityGateError("Gitleaks did not reject the controlled synthetic secret")
        if synthetic in serialized:
            raise SecurityGateError("Gitleaks self-test output was not redacted")
        return {"clean_pass": 1, "synthetic_detected": secret_result["findings"], "redacted": 1}


def evaluate_bandit(data: Any) -> dict[str, Any]:
    if not isinstance(data, Mapping) or not isinstance(data.get("results"), list):
        raise SecurityGateError("Bandit JSON must contain a results array")
    findings: list[dict[str, str]] = []
    for result in data["results"]:
        if not isinstance(result, Mapping):
            raise SecurityGateError("Bandit result entries must be objects")
        severity, confidence = result.get("issue_severity"), result.get("issue_confidence")
        if severity not in {"MEDIUM", "HIGH"} or confidence not in {"MEDIUM", "HIGH"}:
            raise SecurityGateError("Bandit JSON contains a finding below the configured gate")
        findings.append(
            {
                "test_id": str(result.get("test_id", "unknown")),
                "severity": str(severity),
                "confidence": str(confidence),
                "file": str(result.get("filename", "unknown")),
                "line": str(result.get("line_number", "unknown")),
                "text": str(result.get("issue_text", "")),
            }
        )
    return {"status": "PASS" if not findings else "FINDINGS", "findings": findings}


def sanitize_bandit(source: Path, output: Path, text_output: Path) -> None:
    """Export finding metadata without Bandit's source-code excerpts."""
    data = read_json(source, "Bandit")
    result = evaluate_bandit(data)
    findings = result["findings"]
    safe = {
        "results": [
            {
                "test_id": item["test_id"],
                "issue_severity": item["severity"],
                "issue_confidence": item["confidence"],
                "filename": item["file"],
                "line_number": item["line"],
                "issue_text": item["text"],
            }
            for item in findings
        ]
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(safe, indent=2) + "\n", encoding="utf-8")
    lines = ["Bandit: medium/high severity and confidence", f"Findings: {len(findings)}"]
    lines.extend(
        f"{item['test_id']} {item['severity']} {item['confidence']} "
        f"{item['file']}:{item['line']} {item['text']}"
        for item in findings
    )
    text_output.write_text("\n".join(lines) + "\n", encoding="utf-8")


def evaluate_sbom(data: Any, locked: Mapping[str, str]) -> dict[str, Any]:
    if not isinstance(data, Mapping) or not isinstance(data.get("bomFormat"), str):
        raise SecurityGateError("SBOM is not a CycloneDX JSON document")
    if data["bomFormat"] != "CycloneDX" or not isinstance(data.get("components"), list):
        raise SecurityGateError("SBOM has an unsupported format or missing components")
    metadata = data.get("metadata")
    root = metadata.get("component") if isinstance(metadata, Mapping) else None
    if not isinstance(root, Mapping) or normalize_name(str(root.get("name", ""))) != LOCAL_NAME:
        raise SecurityGateError("SBOM application component is missing or incorrect")
    if root.get("version") != LOCAL_VERSION:
        raise SecurityGateError("SBOM application version does not match pyproject.toml")
    components: dict[str, str] = {}
    for component in data["components"]:
        if not isinstance(component, Mapping) or not isinstance(component.get("name"), str):
            raise SecurityGateError("SBOM component entry is invalid")
        name = normalize_name(component["name"])
        version = component.get("version")
        if not isinstance(version, str) or name in components:
            raise SecurityGateError(f"SBOM component version is missing or duplicated: {name}")
        components[name] = version
    missing = sorted(set(locked) - components.keys())
    mismatched = {
        name: {"locked": locked[name], "sbom": components[name]}
        for name in sorted(set(locked) & components.keys())
        if locked[name] != components[name]
    }
    if missing or mismatched:
        raise SecurityGateError(
            f"SBOM inventory mismatch: missing={missing}, version_mismatch={mismatched}"
        )
    return {
        "status": "PASS",
        "format": "CycloneDX",
        "spec_version": data.get("specVersion", "unknown"),
        "application": LOCAL_NAME,
        "application_version": LOCAL_VERSION,
        "locked_packages": len(locked),
        "components": len(components),
    }


def security_summary(
    *,
    lock_path: Path,
    gitleaks_path: Path,
    tracked_gitleaks_path: Path,
    pypi_path: Path,
    osv_path: Path,
    bandit_path: Path,
    sbom_path: Path,
    checks: Mapping[str, str],
) -> tuple[str, bool]:
    locked = locked_packages(lock_path)
    failures: list[str] = []
    evidence: dict[str, str] = {}

    for label, path in (("history", gitleaks_path), ("tracked snapshot", tracked_gitleaks_path)):
        try:
            secrets = evaluate_gitleaks(read_json(path, f"Gitleaks {label}"))
            evidence[f"Gitleaks {label} scan"] = (
                f"{secrets['status']} ({secrets['findings']} findings)"
            )
            if secrets["findings"]:
                failures.append(f"Gitleaks {label} reported findings")
        except SecurityGateError as exc:
            evidence[f"Gitleaks {label} scan"] = "INCOMPLETE"
            failures.append(str(exc))

    for service, path in (("pypi", pypi_path), ("osv", osv_path)):
        try:
            result = evaluate_audit(
                read_json(path, f"{service} audit"),
                locked,
                service=service,
                exit_code=0 if checks.get(f"{service} audit", "failure") == "success" else 1,
            )
            evidence[f"{service.upper()} audit"] = (
                f"{result['status']} ({result['audited_locked_packages']}/"
                f"{result['locked_packages']} locked packages, "
                f"{result['vulnerability_count']} vulnerabilities, "
                f"{len(result['skipped_packages'])} skipped)"
            )
            if result["vulnerability_count"]:
                failures.append(f"{service} audit found vulnerabilities")
        except SecurityGateError as exc:
            evidence[f"{service.upper()} audit"] = "INCOMPLETE"
            failures.append(str(exc))

    try:
        bandit = evaluate_bandit(read_json(bandit_path, "Bandit"))
        evidence["Bandit (medium/high severity and confidence)"] = (
            f"{bandit['status']} ({len(bandit['findings'])} findings)"
        )
        if bandit["findings"]:
            failures.append("Bandit reported gated findings")
    except SecurityGateError as exc:
        evidence["Bandit (medium/high severity and confidence)"] = "INCOMPLETE"
        failures.append(str(exc))

    try:
        sbom = evaluate_sbom(read_json(sbom_path, "SBOM"), locked)
        evidence["CycloneDX SBOM"] = (
            f"{sbom['status']} ({sbom['spec_version']}, {sbom['components']} components, "
            f"{sbom['locked_packages']} lock pins verified)"
        )
    except SecurityGateError as exc:
        evidence["CycloneDX SBOM"] = "INCOMPLETE"
        failures.append(str(exc))

    for name, value in checks.items():
        evidence[f"Workflow step: {name}"] = value or "not run"
        if value.lower() != "success":
            failures.append(f"workflow step did not succeed: {name}={value or 'not run'}")

    passed = not failures
    lines = ["# Security and supply-chain summary", "", "| Check | Result |", "|---|---|"]
    lines.extend(f"| {name} | {value} |" for name, value in evidence.items())
    lines.extend(
        [
            "",
            "## Scope boundaries",
            "",
            "- PyPI and OSV audit installed Python distributions. PyPI skips the unpublished app.",
            "- Python audits exclude browser binaries and test-only axe-core JavaScript.",
            "- The SBOM covers the dev environment and app metadata, not vulnerabilities.",
            "- Bandit gates findings at medium or high severity with medium or high confidence.",
            "",
            f"Overall: **{'PASS' if passed else 'FAIL'}**.",
        ]
    )
    if failures:
        lines.extend(["", "## Failed or incomplete evidence", ""])
        lines.extend(f"- {failure}" for failure in failures)
    lines.append("")
    return "\n".join(lines), passed


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    audit = commands.add_parser("audit-check", help="validate one pip-audit JSON report")
    audit.add_argument("--service", choices=("pypi", "osv"), required=True)
    audit.add_argument("--report", type=Path, required=True)
    audit.add_argument("--lock", type=Path, default=DEFAULT_LOCK)
    audit.add_argument("--exit-code", type=int, default=0)
    audit_run = commands.add_parser("audit-run", help="run pip-audit and record its evidence")
    audit_run.add_argument("--service", choices=("pypi", "osv"), required=True)
    audit_run.add_argument("--output-dir", type=Path, required=True)
    audit_run.add_argument("--lock", type=Path, default=DEFAULT_LOCK)
    secrets = commands.add_parser("gitleaks-self-test", help="test clean, detection and redaction")
    secrets.add_argument("--scanner", type=Path, required=True)
    sbom = commands.add_parser("sbom-check", help="validate a CycloneDX SBOM against the lock")
    sbom.add_argument("--report", type=Path, required=True)
    sbom.add_argument("--lock", type=Path, default=DEFAULT_LOCK)
    sanitize = commands.add_parser("bandit-sanitize", help="export Bandit metadata for upload")
    sanitize.add_argument("--source", type=Path, required=True)
    sanitize.add_argument("--output", type=Path, required=True)
    sanitize.add_argument("--text-output", type=Path, required=True)
    summary = commands.add_parser("summary", help="write evidence-derived security results")
    summary.add_argument("--lock", type=Path, default=DEFAULT_LOCK)
    summary.add_argument("--gitleaks", type=Path, required=True)
    summary.add_argument("--gitleaks-tracked", type=Path, required=True)
    summary.add_argument("--pypi", type=Path, required=True)
    summary.add_argument("--osv", type=Path, required=True)
    summary.add_argument("--bandit", type=Path, required=True)
    summary.add_argument("--sbom", type=Path, required=True)
    summary.add_argument("--output", type=Path, required=True)
    summary.add_argument("--check", action="append", default=[], metavar="NAME=RESULT")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "audit-check":
            result = evaluate_audit(
                read_json(args.report, f"{args.service} audit"),
                locked_packages(args.lock),
                service=args.service,
                exit_code=args.exit_code,
            )
            print(json.dumps(result, sort_keys=True))
            return 1 if result["vulnerability_count"] else 0
        if args.command == "gitleaks-self-test":
            result = run_gitleaks_self_test(args.scanner)
            print(json.dumps(result, sort_keys=True))
            return 0
        if args.command == "audit-run":
            result = run_audit(args.service, args.output_dir, args.lock)
            print(json.dumps(result, sort_keys=True))
            return 0 if result["status"] == "PASS" else 1
        if args.command == "sbom-check":
            result = evaluate_sbom(read_json(args.report, "SBOM"), locked_packages(args.lock))
            print(json.dumps(result, sort_keys=True))
            return 0
        if args.command == "bandit-sanitize":
            sanitize_bandit(args.source, args.output, args.text_output)
            return 0
        checks: dict[str, str] = {}
        for item in args.check:
            name, separator, value = item.partition("=")
            if not separator or not name.strip():
                raise SecurityGateError(f"invalid --check value {item!r}; expected NAME=RESULT")
            checks[name.strip()] = value.strip()
        markdown, passed = security_summary(
            lock_path=args.lock,
            gitleaks_path=args.gitleaks,
            tracked_gitleaks_path=args.gitleaks_tracked,
            pypi_path=args.pypi,
            osv_path=args.osv,
            bandit_path=args.bandit,
            sbom_path=args.sbom,
            checks=checks,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(markdown, encoding="utf-8", newline="\n")
        summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary_path:
            with Path(summary_path).open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(markdown)
        print(markdown, end="")
        return 0 if passed else 1
    except SecurityGateError as exc:
        print(f"security gate error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
