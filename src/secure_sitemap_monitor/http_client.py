"""Pinned-address, bounded synchronous HTTPS GET transport."""

from __future__ import annotations

import random
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin

from urllib3.connection import HTTPSConnection
from urllib3.connectionpool import HTTPSConnectionPool
from urllib3.exceptions import (
    ConnectTimeoutError,
    MaxRetryError,
    NameResolutionError,
    ProtocolError,
    ReadTimeoutError,
    SSLError,
)
from urllib3.util import Timeout

from secure_sitemap_monitor.errors import ErrorCategory, TransportError
from secure_sitemap_monitor.url_policy import (
    Resolver,
    resolve_public_addresses,
    validate_url_syntax,
)

_DNS_RESOLVER_WORKERS = 4
_DNS_RESOLVER_SLOTS = threading.BoundedSemaphore(_DNS_RESOLVER_WORKERS)


def _resolve_addresses_bounded(
    host: str, resolver: Resolver, timeout: float | None
) -> tuple[str, ...]:
    """Bound blocking OS resolver work with a fixed number of daemon workers.

    Python cannot cancel an in-flight getaddrinfo call. If one exceeds its
    deadline, its daemon worker remains occupied until the OS call returns.
    The process-wide semaphore caps that residual work and rejects new lookups
    immediately while capacity is exhausted.
    """
    if not _DNS_RESOLVER_SLOTS.acquire(blocking=False):
        raise TransportError(ErrorCategory.DNS, "DNS resolver capacity is exhausted")
    completed = threading.Event()
    result: dict[str, object] = {}

    def lookup() -> None:
        try:
            result["addresses"] = resolve_public_addresses(host, resolver)
        except Exception as error:
            result["error"] = error
        finally:
            _DNS_RESOLVER_SLOTS.release()
            completed.set()

    worker = threading.Thread(target=lookup, name="sitemap-dns-resolver", daemon=True)
    try:
        worker.start()
    except RuntimeError:
        _DNS_RESOLVER_SLOTS.release()
        raise TransportError(ErrorCategory.DNS, "DNS resolver could not start") from None
    wait_for = timeout if timeout is not None else 10.0
    if wait_for <= 0 or not completed.wait(wait_for):
        raise TransportError(ErrorCategory.DNS, "DNS resolution timed out")
    error = result.get("error")
    if isinstance(error, TransportError):
        raise error
    if error is not None:
        raise TransportError(ErrorCategory.DNS, "target DNS resolution failed") from None
    addresses = result.get("addresses")
    if not isinstance(addresses, tuple):
        raise TransportError(ErrorCategory.DNS, "target DNS resolution failed")
    return addresses


@dataclass(frozen=True, slots=True)
class HTTPResult:
    """Successful bounded GET response metadata and body."""

    body: bytes
    status: int
    response_time_seconds: float
    content_type: str | None
    target_id: str
    attempts: int


class _PinnedHTTPSConnection(HTTPSConnection):
    """Connect to a validated literal IP while retaining host-based TLS checks."""

    def __init__(self, *args: Any, resolver: Resolver, **kwargs: Any) -> None:
        self._resolver = resolver
        super().__init__(*args, **kwargs)

    def _new_conn(self) -> socket.socket:
        started = time.monotonic()
        connect_timeout = self.timeout
        deadline = started + (connect_timeout if connect_timeout is not None else 10.0)
        addresses = _resolve_addresses_bounded(self.host, self._resolver, connect_timeout)
        last_error: OSError | None = None
        for address in addresses:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                conn = socket.create_connection(
                    (address, self.port), remaining, self.source_address
                )
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    conn.close()
                    break
                conn.settimeout(remaining)
                self.timeout = remaining
                return conn
            except OSError as error:
                last_error = error
        if time.monotonic() >= deadline:
            raise ConnectTimeoutError(
                self, self.host, "connection deadline exceeded"
            ) from last_error
        raise OSError("validated destination connection failed") from last_error

    def connect(self) -> None:
        """Classify TCP and TLS handshake timeouts as connection timeouts."""
        try:
            super().connect()
        except TimeoutError as error:
            raise ConnectTimeoutError(
                self, self.host, "connection or TLS handshake timed out"
            ) from error


class _PinnedPool(HTTPSConnectionPool):
    ConnectionCls = _PinnedHTTPSConnection


class SecureHTTPClient:
    """GET-only HTTPS client with pinned destinations and bounded resources."""

    def __init__(
        self,
        *,
        connect_timeout: float = 3.0,
        read_timeout: float = 10.0,
        operation_timeout: float = 30.0,
        max_response_bytes: int = 5_000_000,
        retries: int = 2,
        max_redirects: int = 3,
        resolver: Resolver | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        random_value: Callable[[], float] = random.random,
    ) -> None:
        if min(connect_timeout, read_timeout, operation_timeout) <= 0 or max_response_bytes < 1:
            raise ValueError("timeouts and response limit must be positive")
        if retries < 0 or max_redirects < 0:
            raise ValueError("retry and redirect limits cannot be negative")
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout
        self.operation_timeout = operation_timeout
        self.max_response_bytes = max_response_bytes
        self.retries = retries
        self.max_redirects = max_redirects
        self.resolver = resolver or socket.getaddrinfo
        self.clock = clock
        self.sleep = sleep
        self.random_value = random_value

    def get(
        self,
        url: str,
        *,
        target_id: str,
        request_guard: Callable[[], None] | None = None,
        deadline: float | None = None,
    ) -> HTTPResult:
        start = self.clock()
        current = validate_url_syntax(url).url
        attempts = 0
        redirect_count = 0
        visited = {current}
        while True:
            body, status, headers, attempts = self._attempts(
                current, start, attempts, request_guard=request_guard, deadline=deadline
            )
            if status in (301, 302, 303, 307, 308):
                location = headers.get("location")
                if not location or redirect_count >= self.max_redirects:
                    raise TransportError(
                        ErrorCategory.REDIRECT, "redirect limit or location policy failed"
                    )
                destination = urljoin(current, location)
                validate_url_syntax(destination)
                if destination in visited:
                    raise TransportError(ErrorCategory.REDIRECT, "redirect loop detected")
                visited.add(destination)
                current = destination
                redirect_count += 1
                continue
            if status < 200 or status >= 300:
                raise TransportError(
                    ErrorCategory.HTTP_STATUS, "target returned an unsuccessful HTTP status"
                )
            elapsed = self.clock() - start
            return HTTPResult(
                body, status, elapsed, headers.get("content-type"), target_id, attempts
            )

    def _attempts(
        self,
        url: str,
        start: float,
        prior_attempts: int,
        *,
        request_guard: Callable[[], None] | None = None,
        deadline: float | None = None,
    ) -> tuple[bytes, int, dict[str, str], int]:
        operation_deadline = deadline if deadline is not None else start + self.operation_timeout
        for retry in range(self.retries + 1):
            remaining = operation_deadline - self.clock()
            if remaining <= 0:
                raise TransportError(ErrorCategory.DEADLINE, "operation deadline exceeded")
            attempts = prior_attempts + retry + 1
            try:
                if request_guard is not None:
                    request_guard()
                return (*self._single(url, remaining, operation_deadline), attempts)
            except TransportError as error:
                if error.category not in (
                    ErrorCategory.CONNECT,
                    ErrorCategory.CONNECT_TIMEOUT,
                    ErrorCategory.READ_TIMEOUT,
                    ErrorCategory.DNS,
                ):
                    raise
                if retry >= self.retries:
                    raise
                delay = min(0.25 * (2**retry) * (0.5 + self.random_value()), 2.0)
                remaining = operation_deadline - self.clock()
                if delay >= remaining:
                    raise TransportError(
                        ErrorCategory.DEADLINE, "operation deadline exceeded"
                    ) from None
                self.sleep(delay)
        raise TransportError(ErrorCategory.TRANSPORT, "request failed")

    def _single(
        self, url: str, remaining: float, deadline: float
    ) -> tuple[bytes, int, dict[str, str]]:
        read_timeout_is_deadline_limited = remaining <= self.read_timeout
        validated = validate_url_syntax(url)
        pool = _PinnedPool(
            validated.hostname,
            port=validated.port,
            cert_reqs="CERT_REQUIRED",
            resolver=self.resolver,
            maxsize=1,
            block=True,
        )
        response: Any | None = None
        try:
            response = pool.urlopen(
                "GET",
                url,
                headers={"User-Agent": "secure-sitemap-monitor/0.1", "Accept-Encoding": "identity"},
                redirect=False,
                retries=False,
                preload_content=False,
                decode_content=False,
                timeout=Timeout(
                    total=remaining,
                    connect=min(self.connect_timeout, remaining),
                    read=min(self.read_timeout, remaining),
                ),
            )
            headers = {key.lower(): value for key, value in response.headers.items()}
            encoding = headers.get("content-encoding", "identity").lower()
            if encoding not in ("", "identity"):
                raise TransportError(
                    ErrorCategory.ENCODING, "compressed response encoding is not supported"
                )
            length = headers.get("content-length")
            if length is not None and (
                not length.isdigit() or int(length) > self.max_response_bytes
            ):
                raise TransportError(ErrorCategory.SIZE, "response exceeds configured size limit")
            chunks: list[bytes] = []
            total = 0
            while True:
                remaining = deadline - self.clock()
                if remaining <= 0:
                    raise TransportError(ErrorCategory.DEADLINE, "operation deadline exceeded")
                connection = getattr(response, "_connection", None)
                sock = getattr(connection, "sock", None)
                if sock is not None:
                    sock.settimeout(min(self.read_timeout, remaining))
                # read1 returns after one underlying read.  A full read(amt)
                # may perform several socket reads, each with a fresh socket
                # timeout, allowing a slow peer to extend the operation deadline.
                read_once = getattr(response, "read1", None)
                if read_once is None:
                    read_once = response.read
                chunk = read_once(
                    min(65536, self.max_response_bytes + 1 - total), decode_content=False
                )
                if not chunk:
                    break
                total += len(chunk)
                if total > self.max_response_bytes:
                    raise TransportError(
                        ErrorCategory.SIZE, "response exceeds configured size limit"
                    )
                chunks.append(chunk)
            return b"".join(chunks), response.status, headers
        except TransportError:
            raise
        except NameResolutionError:
            raise TransportError(ErrorCategory.DNS, "target DNS resolution failed") from None
        except SSLError:
            raise TransportError(ErrorCategory.TLS, "TLS certificate verification failed") from None
        except ConnectTimeoutError:
            category = (
                ErrorCategory.DEADLINE
                if self.clock() >= deadline
                else ErrorCategory.CONNECT_TIMEOUT
            )
            raise TransportError(category, "connection timed out") from None
        except ReadTimeoutError:
            category = (
                ErrorCategory.DEADLINE
                if read_timeout_is_deadline_limited or self.clock() >= deadline
                else ErrorCategory.READ_TIMEOUT
            )
            raise TransportError(category, "response read timed out") from None
        except ProtocolError:
            category = ErrorCategory.TLS if response is None else ErrorCategory.TRANSPORT
            message = "TLS handshake failed" if response is None else "response ended unexpectedly"
            raise TransportError(category, message) from None
        except MaxRetryError as error:
            reason = error.reason
            if isinstance(reason, TransportError):
                raise reason from None
            if isinstance(reason, NameResolutionError):
                raise TransportError(ErrorCategory.DNS, "target DNS resolution failed") from None
            if isinstance(reason, SSLError):
                raise TransportError(
                    ErrorCategory.TLS, "TLS certificate verification failed"
                ) from None
            if isinstance(reason, ConnectTimeoutError):
                category = (
                    ErrorCategory.DEADLINE
                    if self.clock() >= deadline
                    else ErrorCategory.CONNECT_TIMEOUT
                )
                raise TransportError(category, "connection timed out") from None
            if isinstance(reason, ReadTimeoutError):
                category = (
                    ErrorCategory.DEADLINE
                    if read_timeout_is_deadline_limited or self.clock() >= deadline
                    else ErrorCategory.READ_TIMEOUT
                )
                raise TransportError(category, "response read timed out") from None
            if isinstance(reason, ProtocolError):
                category = ErrorCategory.TLS if response is None else ErrorCategory.TRANSPORT
                message = "TLS handshake failed"
                if response is not None:
                    message = "response ended unexpectedly"
                raise TransportError(category, message) from None
            raise TransportError(ErrorCategory.CONNECT, "connection failed") from None
        except OSError:
            raise TransportError(ErrorCategory.CONNECT, "connection failed") from None
        finally:
            try:
                if response is not None:
                    response.close()
            finally:
                pool.close()
