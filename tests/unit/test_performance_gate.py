"""Exercise performance evidence failures without running workloads."""

import json
import subprocess
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, tostring

import pytest

from tools import performance_gate
from tools.performance_gate import MEASUREMENTS, PROFILES, validate_evidence


def write_evidence(directory: Path, profile: str) -> None:
    suite = Element("testsuite")
    for node in PROFILES[profile][2]:
        module, name = node.split("::", 1)
        classname = "tests.performance." + module.removesuffix(".py")
        SubElement(suite, "testcase", classname=classname, name=name)
    (directory / "junit.xml").write_bytes(tostring(suite))
    (directory / "benchmark.json").write_text(
        json.dumps(
            {
                "exit_status": 0,
                "measurements": [
                    {
                        "name": name,
                        "entry_count": 100,
                        "document_bytes": 1000,
                        "sample_count": 3,
                        "samples": [{"duration_seconds": 1}] * 3,
                        "render_samples": [{"duration_seconds": 1}] * 3,
                        "duration_seconds": 1,
                        "request_count": 9,
                        "peak_server_handlers": 1,
                        "target_count": 10,
                        "resolver_workers_at_saturation": 4,
                        "workers_after_release": 0,
                        "saturated_callers_total_seconds": 0.01,
                        "signed_requests": 36,
                        "completed_monitor_jobs": 7,
                        "callback_deliveries": 600,
                        "ack_latency_p95_seconds": 0.1,
                        "requested_duration_seconds": 300,
                        "elapsed_seconds": 300,
                        "accepted_requests": 600,
                        "monitor_jobs_completed": 600,
                        "queue_depth_after_drain": 0,
                    }
                    for name in sorted(MEASUREMENTS[profile])
                ],
            }
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize("profile", ["performance-stress", "soak"])
def test_complete_evidence_passes(tmp_path: Path, profile: str) -> None:
    write_evidence(tmp_path, profile)
    assert validate_evidence(profile, tmp_path, 0, False) == []
    assert "| Workload | Observation |" in performance_gate.measurement_summary(tmp_path)


@pytest.mark.parametrize("case_index", [0, 6, 0], ids=["performance", "stress", "soak"])
def test_failed_workload_propagates(tmp_path: Path, case_index: int, request) -> None:
    profile = "soak" if request.node.callspec.id == "soak" else "performance-stress"
    write_evidence(tmp_path, profile)
    from xml.etree.ElementTree import parse

    report = tmp_path / "junit.xml"
    suite = parse(report).getroot()
    SubElement(suite[case_index], "failure")
    report.write_bytes(tostring(suite))
    assert any(
        "unsuccessful test" in error for error in validate_evidence(profile, tmp_path, 1, False)
    )


def test_missing_invalid_and_timed_out_evidence_fail(tmp_path: Path) -> None:
    assert len(validate_evidence("soak", tmp_path, 1, True)) >= 4
    write_evidence(tmp_path, "soak")
    (tmp_path / "benchmark.json").write_text("{invalid", encoding="utf-8")
    assert any("benchmark" in error for error in validate_evidence("soak", tmp_path, 0, False))


def test_wrong_selection_fails_even_with_success_exit(tmp_path: Path) -> None:
    write_evidence(tmp_path, "soak")
    (tmp_path / "junit.xml").write_text(
        '<testsuite><testcase classname="tests.performance.test_other" '
        'name="test_wrong"/></testsuite>',
        encoding="utf-8",
    )
    assert any("selection" in error for error in validate_evidence("soak", tmp_path, 0, False))


def test_invalid_measurement_values_fail(tmp_path: Path) -> None:
    write_evidence(tmp_path, "soak")
    report = tmp_path / "benchmark.json"
    data = json.loads(report.read_text(encoding="utf-8"))
    data["measurements"][0]["callback_deliveries"] = 599
    report.write_text(json.dumps(data), encoding="utf-8")
    assert any("benchmark" in error for error in validate_evidence("soak", tmp_path, 0, False))


def test_timeout_terminates_workload(monkeypatch, tmp_path: Path) -> None:
    class Process:
        pid = 1234

        def wait(self, timeout=None):
            if timeout == 420:
                raise subprocess.TimeoutExpired("pytest", timeout)
            return 1

        def poll(self):
            return 1

    calls = []
    monkeypatch.setattr(performance_gate.subprocess, "Popen", lambda *a, **kw: Process())
    monkeypatch.setattr(performance_gate.sys, "platform", "win32")
    monkeypatch.setattr(performance_gate.subprocess, "run", lambda args, **kw: calls.append(args))
    assert performance_gate.execute_pytest("soak", tmp_path) == (1, True)
    assert Path(calls[0][0]).name == "taskkill.exe"
    assert calls[0][1:] == ["/PID", "1234", "/T", "/F"]


def test_failed_execution_writes_failure_summary(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(performance_gate, "ROOT", tmp_path)
    monkeypatch.setattr(performance_gate, "OUTPUT_ROOT", tmp_path / "reports" / "performance")

    def fail(*args):
        raise OSError("controlled launch failure")

    monkeypatch.setattr(performance_gate, "execute_pytest", fail)
    assert not performance_gate.run_profile("soak")
    result = json.loads((tmp_path / "reports/performance/soak/gate.json").read_text())
    assert result["exit_code"] != 0 and result["errors"]


def test_all_profile_runs_both_and_propagates_failure(monkeypatch) -> None:
    called = []

    def run(profile):
        called.append(profile)
        return profile == "soak"

    monkeypatch.setattr(performance_gate, "run_profile", run)
    monkeypatch.setattr(performance_gate.sys, "argv", ["gate", "--profile", "all"])
    assert performance_gate.main() == 1
    assert called == ["performance-stress", "soak"]


def test_unknown_profile_is_rejected(monkeypatch) -> None:
    monkeypatch.setattr(performance_gate.sys, "argv", ["gate", "--profile", "unexpected"])
    with pytest.raises(SystemExit) as error:
        performance_gate.main()
    assert error.value.code == 2
