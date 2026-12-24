"""Loopback guard and measurement collection for opt-in performance tests."""

from __future__ import annotations

import ipaddress
import json
import os
import socket
import ssl
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import trustme

from tests.integration.https_server import ControlledTLSServer, ResponsePlan, SocketLedger

MEASUREMENTS: list[dict[str, object]] = []


def pytest_sessionstart(session: pytest.Session) -> None:
    MEASUREMENTS.clear()


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    selected = os.environ.get("PHASE055_OUTPUT")
    if not selected:
        return
    root = Path(session.config.rootpath).resolve()
    destination_root = (root / "reports" / "performance").resolve()
    requested = Path(selected)
    destination = (
        (root / requested).resolve() if not requested.is_absolute() else requested.resolve()
    )
    if not destination.is_relative_to(destination_root):
        raise pytest.UsageError("performance output must stay under reports/performance")
    destination.parent.mkdir(parents=True, exist_ok=True)
    document = {
        "exit_status": exitstatus,
        "measurements": MEASUREMENTS,
    }
    destination.write_text(json.dumps(document, indent=2, sort_keys=True), encoding="utf-8")


@pytest.fixture(autouse=True)
def performance_network_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reject DNS and socket connections outside literal loopback addresses."""
    original_getaddrinfo = socket.getaddrinfo
    original_connect = socket.socket.connect

    def loopback(host: object) -> None:
        try:
            address = ipaddress.ip_address(str(host).split("%", maxsplit=1)[0])
        except ValueError as error:
            raise AssertionError("performance test attempted hostname DNS") from error
        if not address.is_loopback:
            raise AssertionError("performance test attempted non-loopback network access")

    def guarded_getaddrinfo(host: object, *args: object, **kwargs: object):
        loopback(host)
        return original_getaddrinfo(host, *args, **kwargs)

    def guarded_connect(connection: socket.socket, address: object) -> None:
        if not isinstance(address, tuple) or not address:
            raise AssertionError("performance test attempted an unpinned socket connection")
        loopback(address[0])
        original_connect(connection, address)

    monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)
    monkeypatch.setattr(socket.socket, "connect", guarded_connect)


@pytest.fixture
def tls_authority() -> trustme.CA:
    return trustme.CA()


@pytest.fixture
def socket_ledger() -> SocketLedger:
    return SocketLedger()


@pytest.fixture
def https_server_factory() -> Iterator[
    Callable[[ssl.SSLContext, tuple[ResponsePlan, ...]], ControlledTLSServer]
]:
    servers: list[ControlledTLSServer] = []

    def start(
        context: ssl.SSLContext,
        plans: tuple[ResponsePlan, ...] = (),
    ) -> ControlledTLSServer:
        server = ControlledTLSServer(context, plans).start()
        servers.append(server)
        return server

    yield start
    for server in reversed(servers):
        server.close()


@pytest.fixture
def record_measurement() -> Callable[[str, dict[str, object]], None]:
    def record(name: str, values: dict[str, object]) -> None:
        MEASUREMENTS.append({"name": name, **values})

    return record


def process_resource_sample() -> dict[str, object]:
    """Return Windows RSS and handle count plus portable Python thread count."""
    sample: dict[str, object] = {
        "active_threads": threading.active_count(),
        "thread_names": sorted(thread.name for thread in threading.enumerate()),
        "rss_bytes": None,
        "handle_count": None,
    }
    if not hasattr(__import__("ctypes"), "windll"):
        return sample

    import ctypes

    class ProcessMemoryCounters(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.c_ulong),
            ("PageFaultCount", ctypes.c_ulong),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    counters = ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    handle = ctypes.windll.kernel32.GetCurrentProcess()
    if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
        sample["rss_bytes"] = int(counters.WorkingSetSize)
    handle_count = ctypes.c_ulong()
    if ctypes.windll.kernel32.GetProcessHandleCount(handle, ctypes.byref(handle_count)):
        sample["handle_count"] = int(handle_count.value)
    return sample


def memory_status() -> dict[str, int]:
    """Return non-identifying host memory totals where Windows exposes them."""
    import ctypes

    class MemoryStatusEx(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    status = MemoryStatusEx()
    status.dwLength = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return {}
    return {
        "total_physical_bytes": int(status.ullTotalPhys),
        "available_physical_bytes_at_start": int(status.ullAvailPhys),
    }
