"""Loopback-only HTTP and HTTPS fixtures for Slack adapter integration tests."""

from __future__ import annotations

import socketserver
import ssl
import threading
import time
from typing import Any
from urllib.parse import urlsplit
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server


class _ThreadingWSGIServer(socketserver.ThreadingMixIn, WSGIServer):
    # Accept the largest synchronized client burst used by the Slack tests.
    request_queue_size = 16
    daemon_threads = True
    block_on_close = True
    allow_reuse_address = False


class _QuietRequestHandler(WSGIRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return


class LocalSlackHTTP:
    """A threaded WSGI server bound only to IPv4 loopback on an ephemeral port."""

    def __init__(self, app: Any) -> None:
        self.server = make_server(
            "127.0.0.1",
            0,
            app,
            server_class=_ThreadingWSGIServer,
            handler_class=_QuietRequestHandler,
        )
        self.thread = threading.Thread(
            target=self.server.serve_forever, name="phase054-local-wsgi", daemon=True
        )

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_port}/slack/commands"

    def start(self) -> LocalSlackHTTP:
        self.thread.start()
        return self

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)


class _CallbackHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        server = self.server
        assert isinstance(server, LocalCallbackHTTPS)
        try:
            tls = server.context.wrap_socket(self.request, server_side=True)
        except (OSError, ssl.SSLError):
            return
        try:
            tls.settimeout(2)
            stream = tls.makefile("rb")
            line = stream.readline(8192).decode("ascii", "replace").strip()
            method, request_target, *_ = line.split()
            path = urlsplit(request_target).path
            peer = self.client_address
            headers: dict[str, str] = {}
            while True:
                line = stream.readline(8192)
                if line in (b"", b"\r\n", b"\n"):
                    break
                name, _, value = line.decode("latin1").partition(":")
                headers[name.lower()] = value.strip()
            size = int(headers.get("content-length", "0"))
            body = stream.read(size)
            server.record(method, path, body, tls.getpeercert(), peer)
            if server.response_delay:
                time.sleep(server.response_delay)
            status = server.status
            reason = "OK" if status == 200 else "Response"
            payload = server.body
            tls.sendall(
                f"HTTP/1.1 {status} {reason}\r\nContent-Length: {len(payload)}\r\n"
                "Connection: close\r\n\r\n".encode("ascii")
                + payload
            )
        except (OSError, ValueError, ssl.SSLError):
            pass
        finally:
            tls.close()


class _ThreadingTCP(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    block_on_close = True
    allow_reuse_address = False


class LocalCallbackHTTPS(_ThreadingTCP):
    """Synthetic HTTPS response receiver with independent request observations."""

    def __init__(
        self,
        context: ssl.SSLContext,
        *,
        status: int = 200,
        body: bytes = b"ok",
        response_delay: float = 0.0,
    ) -> None:
        self.context = context
        self.status = status
        self.body = body
        self.response_delay = response_delay
        self.sni_names: list[str | None] = []
        self.requests: list[tuple[str, str, bytes, dict[str, Any]]] = []
        self.peers: list[tuple[object, ...]] = []
        self._lock = threading.Lock()
        context.set_servername_callback(self._record_sni)
        super().__init__(("127.0.0.1", 0), _CallbackHandler)
        self.thread = threading.Thread(
            target=self.serve_forever, name="phase054-local-callback", daemon=True
        )

    @property
    def port(self) -> int:
        return int(self.server_address[1])

    def start(self) -> LocalCallbackHTTPS:
        self.thread.start()
        return self

    def close(self) -> None:
        self.shutdown()
        self.server_close()
        self.thread.join(timeout=2)

    def _record_sni(self, _sock: ssl.SSLSocket, name: str | None, _context: ssl.SSLContext) -> None:
        with self._lock:
            self.sni_names.append(name)

    def record(
        self, method: str, path: str, body: bytes, cert: dict[str, Any], peer: tuple[object, ...]
    ) -> None:
        with self._lock:
            self.requests.append((method, path, body, cert))
            self.peers.append(peer)
