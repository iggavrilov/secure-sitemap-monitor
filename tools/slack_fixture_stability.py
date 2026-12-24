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
    import urllib.request
    from collections import Counter

    import pytest

    if backlog == "plain":
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            result = pytest.main(["-q", "--tb=short", NODE])
        text = output.getvalue()
        kinds = [
            kind
            for kind in ("ConnectionResetError", "TimeoutError", "URLError", "AssertionError")
            if kind in text
        ]
        print(json.dumps({"exit_code": int(result), "failure_kinds": kinds if result else []}))
        return

    # Match pytest's package name when tests has no __init__.py.
    sys.path.insert(0, str(Path("tests").resolve()))
    from integration import slack_server, test_slack_http

    events: list[str] = []
    server_class = slack_server._ThreadingWSGIServer
    handler_class = slack_server._QuietRequestHandler
    original_accept = server_class.get_request
    original_handle = handler_class.handle
    original_open = test_slack_http.urlopen

    def accept(server):
        result = original_accept(server)
        events.append("accepted")
        return result

    def handle(handler):
        events.append("handler_started")
        try:
            return original_handle(handler)
        except Exception as error:
            events.append("server_" + type(error).__name__)
            raise

    def open_request(*args, **kwargs):
        try:
            return original_open(*args, **kwargs)
        except Exception as error:
            events.append("client_" + type(error).__name__)
            raise

    server_class.get_request = accept
    handler_class.handle = handle
    test_slack_http.urlopen = open_request
    proxy_bypass = urllib.request.proxy_bypass("127.0.0.1")
    if backlog == "direct":
        urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))
    elif backlog != "default":
        server_class.request_queue_size = int(backlog)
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
                "events": dict(Counter(events)),
                "loopback_proxy_bypass": proxy_bypass,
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
        [("default", 5), ("direct", 5), ("64", 5)]
        if args.profile == "diagnose"
        else [("plain", 50)]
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
