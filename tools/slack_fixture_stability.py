"""Repeat the loopback Slack concurrency test on Linux without changing its assertions."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import subprocess
import sys
from pathlib import Path

NODE = (
    "tests/integration/test_slack_concurrency.py::"
    "test_barrier_synchronized_identical_requests_enqueue_and_deliver_once"
)


def counters() -> dict[str, int]:
    """Read Linux listen counters. Other processes may also affect them."""
    try:
        rows = Path("/proc/net/netstat").read_text().splitlines()
        for index, row in enumerate(rows[:-1]):
            if row.startswith("TcpExt:") and "ListenOverflows" in row:
                values = dict(zip(row.split()[1:], rows[index + 1].split()[1:], strict=True))
                return {key: int(values[key]) for key in ("ListenOverflows", "ListenDrops")}
    except (OSError, KeyError, ValueError):
        pass
    return {}


def worker(backlog: str) -> None:
    import pytest

    from tests.integration import slack_server

    if backlog != "default":
        slack_server._ThreadingWSGIServer.request_queue_size = int(backlog)
    output = io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        result = pytest.main(["-q", "--tb=short", NODE])
    text = output.getvalue()
    kinds = [
        kind
        for kind in (
            "ConnectionResetError",
            "TimeoutError",
            "URLError",
            "AssertionError",
            "BrokenPipeError",
        )
        if kind in text
    ]
    print(
        json.dumps(
            {
                "exit_code": int(result),
                "backlog": slack_server._ThreadingWSGIServer.request_queue_size,
                "failure_kinds": kinds if result else [],
            }
        )
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", choices=("diagnose", "stability"))
    parser.add_argument("--worker")
    args = parser.parse_args()
    if args.worker:
        worker(args.worker)
        return 0
    if not args.profile:
        parser.error("--profile is required")
    modes = (
        [("default", 10), ("16", 10), ("64", 10)]
        if args.profile == "diagnose"
        else [("default", 50)]
    )
    report: dict[str, object] = {"profile": args.profile, "trials": []}
    trials: list[dict[str, object]] = []
    for mode, repetitions in modes:
        for index in range(repetitions):
            before = counters()
            process = subprocess.run(
                [sys.executable, "-m", "tools.slack_fixture_stability", "--worker", mode],
                capture_output=True,
                text=True,
                check=True,
            )
            result = json.loads(process.stdout)
            after = counters()
            result["iteration"] = index + 1
            result["listen_counter_delta"] = {
                key: after[key] - value for key, value in before.items() if key in after
            }
            trials.append(result)
    report["trials"] = trials
    report["kernel"] = {}
    for name in ("somaxconn", "tcp_abort_on_overflow"):
        path = Path("/proc/sys/net/core" if name == "somaxconn" else "/proc/sys/net/ipv4") / name
        if path.exists():
            report["kernel"][name] = path.read_text().strip()
    report["failures"] = sum(bool(trial["exit_code"]) for trial in trials)
    destination = Path("reports/stability")
    destination.mkdir(parents=True, exist_ok=True)
    (destination / (args.profile + ".json")).write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps({"profile": args.profile, "trials": len(trials), "failures": report["failures"]})
    )
    # Baseline failures are diagnostic evidence. Stability must pass every trial.
    return int(args.profile == "stability" and bool(report["failures"]))


if __name__ == "__main__":
    raise SystemExit(main())
