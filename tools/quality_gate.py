"""Reproducible checks and evidence summaries for the Phase 06 CI foundation."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from defusedxml import ElementTree as ET
from defusedxml.common import DefusedXmlException

ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = ROOT / "src" / "secure_sitemap_monitor"
DEFAULT_COVERAGE_JSON = ROOT / "reports" / "ci" / "coverage.json"
DEFAULT_JUNIT = ROOT / "reports" / "ci" / "junit.xml"
DEFAULT_COVERAGE_XML = ROOT / "reports" / "ci" / "coverage.xml"
DEFAULT_DIST = ROOT / "dist"
DEFAULT_SUMMARY = ROOT / "reports" / "ci" / "quality-gate-summary.md"
THRESHOLD = 90.0


class GateError(ValueError):
    """A quality gate could not verify its required evidence."""


def _normalized_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _module_name(path: str) -> str | None:
    normalized = path.replace("\\", "/")
    marker = "src/secure_sitemap_monitor/"
    if marker not in normalized:
        return None
    relative = normalized.split(marker, maxsplit=1)[1]
    if not relative.endswith(".py"):
        return None
    return "secure_sitemap_monitor." + relative[:-3].replace("/", ".")


def production_modules(source_root: Path = SOURCE_ROOT) -> set[str]:
    """Return every importable production module, including package initializers."""
    if not source_root.is_dir():
        raise GateError(f"production source directory is missing: {source_root}")
    package_root = source_root.parent
    result: set[str] = set()
    for path in source_root.rglob("*.py"):
        relative = path.relative_to(package_root).with_suffix("")
        result.add(".".join(relative.parts))
    if not result:
        raise GateError(f"no production Python modules found under {source_root}")
    return result


def evaluate_coverage(
    data: Any,
    expected_modules: set[str],
    threshold: float = THRESHOLD,
) -> tuple[float, dict[str, float]]:
    """Validate overall and every-module branch-aware coverage from coverage.py JSON."""
    if not isinstance(threshold, (int, float)) or isinstance(threshold, bool):
        raise GateError("coverage threshold must be numeric")
    if not math.isfinite(float(threshold)) or not 0 <= threshold <= 100:
        raise GateError("coverage threshold must be between 0 and 100")
    if not isinstance(data, Mapping):
        raise GateError("coverage JSON root must be an object")
    totals, files = data.get("totals"), data.get("files")
    if not isinstance(totals, Mapping) or not isinstance(files, Mapping):
        raise GateError("coverage JSON must contain totals and files objects")

    def percentage(value: Any, context: str) -> float:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise GateError(f"{context} is missing a numeric percent_covered")
        result = float(value)
        if not math.isfinite(result) or not 0 <= result <= 100:
            raise GateError(f"{context} percent_covered must be between 0 and 100")
        return result

    overall = percentage(totals.get("percent_covered"), "overall coverage")
    by_module: dict[str, float] = {}
    for path, details in files.items():
        if not isinstance(path, str) or not isinstance(details, Mapping):
            raise GateError("coverage file entries must map paths to objects")
        module = _module_name(path)
        if module is not None:
            if module in by_module:
                raise GateError(f"coverage JSON contains duplicate module entries: {module}")
            summary = details.get("summary")
            if not isinstance(summary, Mapping):
                raise GateError(f"coverage JSON has no summary for {module}")
            by_module[module] = percentage(summary.get("percent_covered"), module)

    missing = sorted(expected_modules - by_module.keys())
    if missing:
        raise GateError("coverage JSON is missing production modules: " + ", ".join(missing))
    below = {
        name: by_module[name] for name in sorted(expected_modules) if by_module[name] < threshold
    }
    failures: list[str] = []
    if overall < threshold:
        failures.append(f"overall coverage {overall:.2f}% is below {threshold:.2f}%")
    if below:
        details = ", ".join(f"{name}={value:.2f}%" for name, value in below.items())
        failures.append(f"production modules below {threshold:.2f}%: {details}")
    if failures:
        raise GateError("; ".join(failures))
    return overall, {name: by_module[name] for name in sorted(expected_modules)}


def load_coverage(path: Path, source_root: Path = SOURCE_ROOT) -> tuple[float, dict[str, float]]:
    if not path.is_file():
        raise GateError(f"required coverage report is missing: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GateError(f"cannot read valid coverage JSON at {path}: {exc}") from exc
    return evaluate_coverage(data, production_modules(source_root))


def read_coverage(path: Path, source_root: Path = SOURCE_ROOT) -> tuple[float, dict[str, float]]:
    """Read validated total/module values without applying the pass threshold."""
    if not path.is_file():
        raise GateError(f"required coverage report is missing: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GateError(f"cannot read valid coverage JSON at {path}: {exc}") from exc
    expected = production_modules(source_root)
    if not isinstance(data, Mapping):
        raise GateError("coverage JSON root must be an object")
    totals, files = data.get("totals"), data.get("files")
    if not isinstance(totals, Mapping) or not isinstance(files, Mapping):
        raise GateError("coverage JSON must contain totals and files objects")

    def percent(value: Any, context: str) -> float:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise GateError(f"{context} is missing a numeric percent_covered")
        result = float(value)
        if not math.isfinite(result) or not 0 <= result <= 100:
            raise GateError(f"{context} percent_covered must be between 0 and 100")
        return result

    overall = percent(totals.get("percent_covered"), "overall coverage")
    modules: dict[str, float] = {}
    for filename, details in files.items():
        if not isinstance(filename, str) or not isinstance(details, Mapping):
            raise GateError("coverage file entries must map paths to objects")
        module = _module_name(filename)
        if module is None:
            continue
        summary = details.get("summary")
        if not isinstance(summary, Mapping):
            raise GateError(f"coverage JSON has no summary for {module}")
        if module in modules:
            raise GateError(f"coverage JSON contains duplicate module entries: {module}")
        modules[module] = percent(summary.get("percent_covered"), module)
    missing = sorted(expected - modules.keys())
    if missing:
        raise GateError("coverage JSON is missing production modules: " + ", ".join(missing))
    return overall, {name: modules[name] for name in sorted(expected)}


def verify_lock(lock_path: Path) -> tuple[int, int]:
    """Require the installed non-project distributions to exactly match the lock."""
    if not lock_path.is_file():
        raise GateError(f"dependency lock is missing: {lock_path}")
    locked: dict[str, str] = {}
    for line_number, raw in enumerate(lock_path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)==([^\s;]+)", line)
        if match is None:
            raise GateError(f"lock line {line_number} is not an exact name==version pin")
        name = _normalized_name(match.group(1))
        if name in locked:
            raise GateError(f"duplicate dependency in lock: {match.group(1)}")
        locked[name] = match.group(2)

    try:
        from importlib.metadata import distributions

        installed: dict[str, str] = {}
        for dist in distributions():
            name = dist.metadata["Name"]
            if name and _normalized_name(name) != "secure-sitemap-monitor":
                installed[_normalized_name(name)] = dist.version
    except Exception as exc:  # pragma: no cover - environment failure path
        raise GateError(f"cannot inspect installed distributions: {exc}") from exc

    missing = {name: version for name, version in locked.items() if name not in installed}
    extra = {name: version for name, version in installed.items() if name not in locked}
    mismatch = {
        name: (locked[name], installed[name])
        for name in locked.keys() & installed.keys()
        if locked[name] != installed[name]
    }
    if missing or extra or mismatch:
        raise GateError(
            "dependency lock mismatch: "
            f"missing={missing}, extra={extra}, version_mismatch={mismatch}"
        )
    return len(locked), len(installed)


def _run(arguments: Sequence[str], cwd: Path = ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(arguments),
        cwd=cwd,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def cli_smoke(output_dir: Path) -> None:
    executable = shutil.which("secure-sitemap-monitor")
    if executable is None:
        script_directory = Path(sys.executable).parent
        names = (
            ("secure-sitemap-monitor.exe", "sitemap-monitor-script.py")
            if os.name == "nt"
            else ("secure-sitemap-monitor",)
        )
        executable = next(
            (str(script_directory / name) for name in names if (script_directory / name).is_file()),
            None,
        )
    if executable is None:
        raise GateError(
            "installed secure-sitemap-monitor console entry point was not found on PATH"
        )
    for args in (["--help"], ["--version"], ["validate-config", "--config", "config/example.toml"]):
        result = _run([executable, *args])
        if result.returncode != 0:
            raise GateError(
                f"CLI smoke command failed ({result.returncode}): "
                f"secure-sitemap-monitor {' '.join(args)}\n"
                f"{result.stdout}{result.stderr}"
            )

    output_dir.mkdir(parents=True, exist_ok=True)
    demo_path = output_dir / "offline-demo.json"
    demo_path.unlink(missing_ok=True)
    result = _run([executable, "demo", "--format", "json", "--output", str(demo_path), "--force"])
    if result.returncode != 1 or not demo_path.is_file():
        raise GateError(
            "offline demo did not produce its documented synthetic failed-result report "
            f"(exit={result.returncode})\n{result.stdout}{result.stderr}"
        )
    try:
        report = json.loads(demo_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GateError(f"offline demo report is invalid: {exc}") from exc
    if not isinstance(report, dict) or not isinstance(report.get("summary"), dict):
        raise GateError("offline demo report is missing its summary object")


def _junit_counts(path: Path) -> dict[str, int]:
    if not path.is_file():
        raise GateError(f"required JUnit report is missing: {path}")
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError, DefusedXmlException) as exc:
        raise GateError(f"cannot read valid JUnit XML at {path}: {exc}") from exc
    if root is None:
        raise GateError(f"JUnit XML has no root element: {path}")
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    counts = {name: 0 for name in ("tests", "failures", "errors", "skipped")}
    for suite in suites:
        for key in counts:
            try:
                counts[key] += int(suite.attrib.get(key, "0"))
            except ValueError as exc:
                raise GateError(f"JUnit has invalid {key} count") from exc
    counts["passed"] = counts["tests"] - counts["failures"] - counts["errors"] - counts["skipped"]
    if counts["passed"] < 0:
        raise GateError("JUnit failure/skip counts exceed the total test count")
    return counts


def _result_markdown(
    junit: Path,
    coverage: Path,
    coverage_xml: Path,
    dist_dir: Path,
    check_results: Mapping[str, str],
) -> tuple[str, bool]:
    tests = _junit_counts(junit)
    overall, modules = read_coverage(coverage)
    failures: list[str] = []
    if not coverage_xml.is_file():
        failures.append(f"coverage XML missing: {coverage_xml}")
    wheels = sorted(dist_dir.glob("*.whl"))
    sdists = sorted([*dist_dir.glob("*.tar.gz"), *dist_dir.glob("*.zip")])
    if not wheels:
        failures.append("wheel artifact missing")
    if not sdists:
        failures.append("source distribution artifact missing")

    rows = [(name, value or "not run") for name, value in check_results.items()]
    rows.extend(
        [
            (
                "Tests",
                f"{tests['passed']} passed / {tests['failures']} failed / "
                f"{tests['errors']} errors / {tests['skipped']} skipped of {tests['tests']}",
            ),
            ("Branch-aware total coverage", f"{overall:.2f}% (minimum {THRESHOLD:.0f}%)"),
            (
                "Per-module coverage",
                f"{sum(value >= THRESHOLD for value in modules.values())}/{len(modules)} "
                f"modules meet {THRESHOLD:.0f}%",
            ),
            ("Wheel", ", ".join(path.name for path in wheels) if wheels else "missing"),
            (
                "Source distribution",
                ", ".join(path.name for path in sdists) if sdists else "missing",
            ),
            ("JUnit and coverage XML/JSON", "present" if coverage_xml.is_file() else "incomplete"),
        ]
    )
    check_failed = any(
        value.lower() not in {"success", "passed", "pass"}
        for _, value in rows[: len(check_results)]
    )
    coverage_failed = overall < THRESHOLD or any(value < THRESHOLD for value in modules.values())
    test_failed = tests["failures"] > 0 or tests["errors"] > 0 or tests["tests"] == 0
    ok = not check_failed and not coverage_failed and not test_failed and not failures
    lines = ["# CI quality-gate summary", "", "| Gate | Result |", "|---|---|"]
    lines.extend(f"| {name} | {value} |" for name, value in rows)
    lines.extend(["", "## Production-module coverage", "", "| Module | Coverage |", "|---|---:|"])
    lines.extend(f"| `{name}` | {value:.2f}% |" for name, value in modules.items())
    lines.extend(["", f"Overall: **{'PASS' if ok else 'FAIL'}**."])
    if failures:
        lines.extend(["", "Missing or invalid required evidence:"])
        lines.extend(f"- {failure}" for failure in failures)
    lines.append("")
    return "\n".join(lines), ok


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    lock = commands.add_parser("lock", help="verify installed packages against the exact lock")
    lock.add_argument("--lock", type=Path, default=ROOT / "requirements-dev.lock")
    coverage = commands.add_parser("coverage", help="enforce overall and per-module coverage")
    coverage.add_argument("--report", type=Path, default=DEFAULT_COVERAGE_JSON)
    cli = commands.add_parser(
        "cli-smoke", help="run offline CLI help, validation, version, and demo checks"
    )
    cli.add_argument("--output-dir", type=Path, default=ROOT / "reports" / "ci")
    summary = commands.add_parser(
        "summary", help="write a summary from actual CI results and artifacts"
    )
    summary.add_argument("--junit", type=Path, default=DEFAULT_JUNIT)
    summary.add_argument("--coverage", type=Path, default=DEFAULT_COVERAGE_JSON)
    summary.add_argument("--coverage-xml", type=Path, default=DEFAULT_COVERAGE_XML)
    summary.add_argument("--dist-dir", type=Path, default=DEFAULT_DIST)
    summary.add_argument("--output", type=Path, default=DEFAULT_SUMMARY)
    summary.add_argument(
        "--check",
        action="append",
        default=[],
        metavar="NAME=RESULT",
        help="gate result, normally set from workflow step outcomes",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "lock":
            locked, installed = verify_lock(args.lock)
            print(f"Dependency lock matches: {installed}/{locked} exact third-party distributions.")
            return 0
        if args.command == "coverage":
            overall, modules = load_coverage(args.report)
            print(f"Branch-aware overall coverage: {overall:.2f}% (minimum {THRESHOLD:.0f}%).")
            for name, percent in modules.items():
                print(f"{name}: {percent:.2f}%")
            return 0
        if args.command == "cli-smoke":
            cli_smoke(args.output_dir)
            print("CLI help, version, config validation, and offline demo passed.")
            return 0
        results: dict[str, str] = {}
        for item in args.check:
            name, separator, result = item.partition("=")
            if not separator or not name.strip():
                raise GateError(f"invalid --check value {item!r}; expected NAME=RESULT")
            results[name.strip()] = result.strip()
        markdown, ok = _result_markdown(
            args.junit,
            args.coverage,
            args.coverage_xml,
            args.dist_dir,
            results,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(markdown, encoding="utf-8", newline="\n")
        summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary_path:
            with Path(summary_path).open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(markdown)
        print(markdown, end="")
        return 0 if ok else 1
    except (GateError, OSError) as exc:
        print(f"quality gate error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
