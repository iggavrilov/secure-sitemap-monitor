"""Run bounded opt-in workloads and verify their JUnit and measurement evidence."""

from __future__ import annotations

import argparse
import json
import math
import os
import signal
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from defusedxml import ElementTree as ET
from defusedxml.common import DefusedXmlException

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_ROOT = ROOT / "reports" / "performance"
PREFIX = "tests/performance/"
PERFORMANCE_CASES = (
    "test_dns_resilience.py::test_four_worker_saturation_fails_closed_then_restores_monitor_and_callback",
    "test_dns_resilience.py::test_daemon_resolver_worker_does_not_hold_process_shutdown",
    *(
        f"test_monitoring_load.py::test_actual_https_monitoring_obeys_global_and_per_host_worker_limits[{n}]"
        for n in (1, 2, 4, 8)
    ),
    "test_monitoring_load.py::test_shared_request_budget_stops_actual_https_load_without_false_health",
    "test_monitoring_load.py::test_pending_queue_limit_fails_closed_under_index_workload",
    "test_monitoring_load.py::test_recursion_depth_limit_rejects_nested_workload",
    *(
        f"test_report_performance.py::test_production_report_pipeline_scales_and_preserves_output_safety[{n}]"
        for n in (10, 500)
    ),
    *(
        f"test_sitemap_scalability.py::test_sitemap_parser_scales_within_existing_document_limit[{n}]"
        for n in (100, 1000, 10000, 50000)
    ),
    "test_sitemap_scalability.py::test_sitemap_entry_and_byte_limits_reject_oversized_workloads",
    "test_sitemap_scalability.py::test_sitemap_xml_nesting_limit_rejects_deep_workload",
    "test_slack_load.py::test_signed_slack_load_respects_workers_queue_and_duplicate_delivery_bounds",
)
SOAK_CASES = ("test_soak.py::test_five_minute_paced_endpoint_and_callback_soak",)
PROFILES = {
    "performance-stress": ("performance or stress", 600, PERFORMANCE_CASES),
    "soak": ("soak", 420, SOAK_CASES),
}
MEASUREMENTS = {
    "performance-stress": {
        "dns_four_slot_saturation_and_recovery",
        "slack_bounded_queue_load",
        *(f"monitor_concurrency_{n}" for n in (1, 2, 4, 8)),
        *(f"report_pipeline_{n}_targets" for n in (10, 500)),
        *(f"sitemap_parse_{n}" for n in (100, 1000, 10000, 50000)),
    },
    "soak": {"slack_endpoint_callback_soak"},
}


def valid_measurement(item: dict[str, Any]) -> bool:
    name = item.get("name", "")
    numbers: tuple[str, ...]
    if name.startswith("sitemap_parse_"):
        numbers, samples = ("entry_count", "document_bytes", "sample_count"), "samples"
    elif name.startswith("monitor_concurrency_"):
        numbers, samples = ("duration_seconds", "request_count", "peak_server_handlers"), None
    elif name.startswith("report_pipeline_"):
        numbers, samples = ("target_count", "sample_count"), "render_samples"
    elif name == "dns_four_slot_saturation_and_recovery":
        numbers, samples = (
            (
                "resolver_workers_at_saturation",
                "workers_after_release",
                "saturated_callers_total_seconds",
            ),
            None,
        )
    elif name == "slack_bounded_queue_load":
        numbers, samples = (
            (
                "signed_requests",
                "completed_monitor_jobs",
                "callback_deliveries",
                "ack_latency_p95_seconds",
            ),
            None,
        )
    elif name == "slack_endpoint_callback_soak":
        numbers, samples = (
            (
                "requested_duration_seconds",
                "elapsed_seconds",
                "accepted_requests",
                "monitor_jobs_completed",
                "callback_deliveries",
                "queue_depth_after_drain",
            ),
            None,
        )
        if (
            item.get("requested_duration_seconds"),
            item.get("accepted_requests"),
            item.get("monitor_jobs_completed"),
            item.get("callback_deliveries"),
            item.get("queue_depth_after_drain"),
        ) != (300, 600, 600, 600, 0):
            return False
    else:
        return False
    if any(
        type(item.get(key)) not in (int, float) or not math.isfinite(item[key]) or item[key] < 0
        for key in numbers
    ):
        return False
    return samples is None or (
        isinstance(item.get(samples), list)
        and len(item[samples]) == 3
        and all(
            isinstance(sample, dict)
            and type(sample.get("duration_seconds")) in (int, float)
            and math.isfinite(sample["duration_seconds"])
            and sample["duration_seconds"] > 0
            for sample in item[samples]
        )
    )


def validate_evidence(profile: str, directory: Path, exit_code: int, timed_out: bool) -> list[str]:
    """Return all failures, including missing, stale-selection and incomplete evidence."""
    errors = []
    if timed_out:
        errors.append("workload timed out or was interrupted")
    if exit_code != 0:
        errors.append(f"pytest exited with status {exit_code}")
    try:
        root = ET.parse(directory / "junit.xml").getroot()
        if root is None:
            raise ValueError("JUnit has no root")
        cases = list(root.iter("testcase"))
        actual = []
        for case in cases:
            module = case.get("classname", "").replace(".", "/")
            actual.append(f"{module}.py::{case.get('name', '')}")
            if any(case.find(tag) is not None for tag in ("failure", "error", "skipped")):
                errors.append(f"unsuccessful test: {actual[-1]}")
        expected = {PREFIX + case for case in PROFILES[profile][2]}
        if len(actual) != len(expected) or set(actual) != expected:
            errors.append(f"incorrect test selection: expected {len(expected)}, got {len(actual)}")
    except (OSError, ValueError, ET.ParseError, DefusedXmlException, AttributeError) as error:
        errors.append(f"invalid or missing JUnit evidence: {type(error).__name__}")
    try:
        data: Any = json.loads((directory / "benchmark.json").read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("exit_status") != 0:
            raise ValueError("benchmark did not complete successfully")
        measurements = data.get("measurements")
        if not isinstance(measurements, list):
            raise ValueError("measurements must be an array")
        names = [item.get("name") if isinstance(item, dict) else None for item in measurements]
        if len(names) != len(MEASUREMENTS[profile]) or set(names) != MEASUREMENTS[profile]:
            raise ValueError("missing, duplicate or unexpected measurements")
        if not all(valid_measurement(item) for item in measurements):
            raise ValueError("invalid measurement values")
    except (OSError, ValueError, TypeError) as error:
        errors.append(f"invalid or missing benchmark evidence: {type(error).__name__}")
    return errors


def measurement_summary(directory: Path) -> list[str]:
    """Summarize validated measurements without copying raw resource details."""
    data = json.loads((directory / "benchmark.json").read_text(encoding="utf-8"))
    lines = ["", "| Workload | Observation |", "|---|---|"]
    for item in data["measurements"]:
        if item["name"].startswith(("sitemap_parse_", "report_pipeline_")):
            samples = (
                item["samples"]
                if item["name"].startswith("sitemap_parse_")
                else item["render_samples"]
            )
            median = statistics.median(sample["duration_seconds"] for sample in samples)
            observation = f"Median {median:.4f} seconds across {len(samples)} samples"
        elif item["name"] == "slack_endpoint_callback_soak":
            observation = (
                f"{item['accepted_requests']} requests and {item['callback_deliveries']} callbacks"
            )
        elif item["name"] == "dns_four_slot_saturation_and_recovery":
            observation = (
                f"{item['resolver_workers_at_saturation']} slots, "
                f"{item['workers_after_release']} after release"
            )
        elif item["name"] == "slack_bounded_queue_load":
            observation = (
                f"{item['completed_monitor_jobs']} jobs, {item['callback_deliveries']} callbacks"
            )
        else:
            observation = (
                f"{item['request_count']} requests in {item['duration_seconds']:.4f} seconds"
            )
        lines.append(f"| `{item['name']}` | {observation} |")
    return lines


def execute_pytest(profile: str, directory: Path) -> tuple[int, bool]:
    marker, timeout, _ = PROFILES[profile]
    environment = os.environ.copy()
    environment.pop("PYTEST_ADDOPTS", None)
    environment["PHASE055_SOAK_SECONDS"] = "300"
    environment["PHASE055_OUTPUT"] = str(directory / "benchmark.json")
    command = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-o",
        "junit_family=legacy",
        "-m",
        marker,
        "tests/performance",
        "--junitxml",
        str(directory / "junit.xml"),
    ]
    process = subprocess.Popen(
        command, cwd=ROOT, env=environment, start_new_session=os.name != "nt"
    )
    try:
        return process.wait(timeout=timeout), False
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        if sys.platform == "win32":
            try:
                taskkill = (
                    Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
                )
                subprocess.run(
                    [str(taskkill), "/PID", str(process.pid), "/T", "/F"], check=False, timeout=15
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
            if process.poll() is None:
                process.kill()
        else:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        process.wait(timeout=15)
        return 1, True


def run_profile(profile: str) -> bool:
    directory = (OUTPUT_ROOT / profile).resolve()
    if not directory.is_relative_to(ROOT) or not directory.is_relative_to(OUTPUT_ROOT.resolve()):
        raise ValueError("performance output must remain inside the project")
    directory.mkdir(parents=True, exist_ok=True)
    for name in ("junit.xml", "benchmark.json", "gate.json", "summary.md"):
        (directory / name).unlink(missing_ok=True)
    started = time.monotonic()
    try:
        code, timed_out = execute_pytest(profile, directory)
    except (OSError, subprocess.TimeoutExpired):
        code, timed_out = 1, False
    errors = validate_evidence(profile, directory, code, timed_out)
    result = {
        "profile": profile,
        "exit_code": code,
        "timed_out": timed_out,
        "duration_seconds": round(time.monotonic() - started, 3),
        "errors": errors,
    }
    (directory / "gate.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    lines = [
        f"## {profile}",
        "",
        f"Result: {'FAIL' if errors else 'PASS'}",
        f"Duration: {result['duration_seconds']} seconds",
        *[f"- {e}" for e in errors],
        "",
    ]
    if not errors:
        lines.extend(measurement_summary(directory))
        lines.append("")
    summary = "\n".join(lines)
    (directory / "summary.md").write_text(summary, encoding="utf-8")
    if target := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(target).open("a", encoding="utf-8") as handle:
            handle.write(summary)
    print(summary)
    return not errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=(*PROFILES, "all"), required=True)
    args = parser.parse_args()
    profiles = tuple(PROFILES) if args.profile == "all" else (args.profile,)
    results = [run_profile(profile) for profile in profiles]
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
