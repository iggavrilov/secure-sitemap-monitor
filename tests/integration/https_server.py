"""Small loopback-only HTTPS server used by transport integration tests."""

from __future__ import annotations

import socket
import socketserver
import ssl
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from http import HTTPStatus
from urllib.parse import urlsplit


@dataclass(slots=True)
class ResponsePlan:
    status: int = 200
    body: bytes = b"local-ok"
    headers: tuple[tuple[str, str], ...] = ()
    header_delay: float = 0.0
    chunks: tuple[bytes, ...] | None = None
    chunk_delay: float = 0.0
    chunked: bool = False
    invalid_chunk: bool = False
    content_length: int | str | None = None
    omit_content_length: bool = False
    close_without_response: bool = False
    handshake_delay: float = 0.0
    plaintext: bool = False


class _TLSHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        server = self.server
        assert isinstance(server, ControlledTLSServer)
        plan = server.next_plan()
        if plan.handshake_delay:
            time.sleep(plan.handshake_delay)
        if plan.plaintext:
            self.request.sendall(b"this is not TLS")
            return
        try:
            connection = server.context.wrap_socket(self.request, server_side=True)
        except (OSError, ssl.SSLError):
            server.record_handshake_failure()
            return

        server.record_handshake_success()
        reader = None
        try:
            connection.settimeout(2.0)
            reader = connection.makefile("rb")
            request_line = reader.readline(8192)
            if not request_line:
                return
            words = request_line.decode("ascii", "replace").strip().split()
            while True:
                line = reader.readline(8192)
                if line in (b"", b"\r\n", b"\n"):
                    break
            if len(words) < 2:
                return
            # urllib3 sends absolute-form request targets; record the path so
            # tests can assert the application resource independent of form.
            request_path = urlsplit(words[1]).path or words[1]
            server.record_request(request_path)
            plan = server.route_plan(request_path, plan)
            if plan.close_without_response:
                return
            if plan.header_delay:
                time.sleep(plan.header_delay)
            reason = HTTPStatus(plan.status).phrase
            connection.sendall(f"HTTP/1.1 {plan.status} {reason}\r\n".encode("ascii"))
            headers = list(plan.headers)
            lower_names = {name.lower() for name, _ in headers}
            if plan.chunked and "transfer-encoding" not in lower_names:
                headers.append(("Transfer-Encoding", "chunked"))
            elif not plan.omit_content_length and "content-length" not in lower_names:
                length: int | str = (
                    len(plan.body) if plan.content_length is None else plan.content_length
                )
                headers.append(("Content-Length", str(length)))
            headers.append(("Connection", "close"))
            connection.sendall(
                "".join(f"{name}: {value}\r\n" for name, value in headers).encode("ascii") + b"\r\n"
            )
            if plan.invalid_chunk:
                connection.sendall(b"Z\r\ninvalid\r\n0\r\n\r\n")
                return
            if plan.chunked:
                chunks = plan.chunks if plan.chunks is not None else (plan.body,)
                for chunk in chunks:
                    if plan.chunk_delay:
                        time.sleep(plan.chunk_delay)
                    connection.sendall(f"{len(chunk):X}\r\n".encode("ascii") + chunk + b"\r\n")
                connection.sendall(b"0\r\n\r\n")
            else:
                chunks = plan.chunks if plan.chunks is not None else (plan.body,)
                for chunk in chunks:
                    if plan.chunk_delay:
                        time.sleep(plan.chunk_delay)
                    connection.sendall(chunk)
        except (BrokenPipeError, ConnectionResetError, OSError, ssl.SSLError):
            server.record_connection_error()
        finally:
            if reader is not None:
                try:
                    reader.close()
                except OSError:
                    pass
            connection.close()


class ControlledTLSServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    """Threaded HTTPS test server bound only to an IPv4/IPv6 loopback address."""

    allow_reuse_address = False
    daemon_threads = True
    block_on_close = True
    request_queue_size = 16

    def __init__(
        self,
        context: ssl.SSLContext,
        plans: tuple[ResponsePlan, ...] = (),
        *,
        family: int = socket.AF_INET,
    ) -> None:
        if family == socket.AF_INET:
            host = "127.0.0.1"
        elif family == socket.AF_INET6:
            host = "::1"
        else:
            raise ValueError("only loopback IPv4 and IPv6 are supported")
        self.address_family = family
        self.context = context
        self._plans = deque(plans)
        self._routes: dict[str, deque[ResponsePlan]] = {}
        self._lock = threading.Lock()
        self.sni_names: list[str | None] = []
        self.accepted_peers: list[tuple[object, ...]] = []
        self.request_paths: list[str] = []
        self.handshakes = 0
        self.handshake_failures = 0
        self.connection_errors = 0
        self.active_handlers = 0
        self.peak_active_handlers = 0
        self._thread: threading.Thread | None = None
        self._closed = False
        context.set_servername_callback(self._record_sni)
        super().__init__((host, 0), _TLSHandler, bind_and_activate=True)

    @property
    def host(self) -> str:
        return str(self.server_address[0])

    @property
    def port(self) -> int:
        return int(self.server_address[1])

    def start(self) -> ControlledTLSServer:
        if self._thread is not None:
            raise RuntimeError("server was already started")
        self._thread = threading.Thread(
            target=self.serve_forever,
            kwargs={"poll_interval": 0.02},
            name="phase051-local-https-server",
            daemon=True,
        )
        self._thread.start()
        return self

    def close(self) -> None:
        if self._closed:
            return
        if self._thread is not None and self._thread.is_alive():
            self.shutdown()
        self.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        self._closed = True

    def process_request_thread(
        self, request: socket.socket, client_address: tuple[object, ...]
    ) -> None:
        with self._lock:
            self.active_handlers += 1
            self.peak_active_handlers = max(self.peak_active_handlers, self.active_handlers)
            self.accepted_peers.append(client_address)
        try:
            super().process_request_thread(request, client_address)
        finally:
            with self._lock:
                self.active_handlers -= 1

    def next_plan(self) -> ResponsePlan:
        with self._lock:
            return self._plans.popleft() if self._plans else ResponsePlan()

    def _record_sni(
        self, _connection: ssl.SSLSocket, server_name: str | None, _context: ssl.SSLContext
    ) -> None:
        with self._lock:
            self.sni_names.append(server_name)

    def record_handshake_success(self) -> None:
        with self._lock:
            self.handshakes += 1

    def record_handshake_failure(self) -> None:
        with self._lock:
            self.handshake_failures += 1

    def record_request(self, path: str) -> None:
        with self._lock:
            self.request_paths.append(path)

    def set_route(self, path: str, plan: ResponsePlan) -> None:
        """Select a deterministic response by request path for E2E sitemap fixtures."""
        if not path.startswith("/") or "?" in path or "#" in path:
            raise ValueError("route must be a local absolute path")
        with self._lock:
            self._routes.setdefault(path, deque()).append(plan)

    def route_plan(self, path: str, fallback: ResponsePlan) -> ResponsePlan:
        with self._lock:
            plans = self._routes.get(path)
            if not plans:
                return fallback
            if len(plans) == 1:
                return plans[0]
            return plans.popleft()

    def record_connection_error(self) -> None:
        with self._lock:
            self.connection_errors += 1


@dataclass(slots=True)
class SocketLedger:
    attempts: list[tuple[tuple[object, ...], tuple[object, ...]]] = field(default_factory=list)
    sockets: list[socket.socket] = field(default_factory=list)
    pool_closes: int = 0
    before_connect: Callable[[tuple[object, ...]], None] | None = None
