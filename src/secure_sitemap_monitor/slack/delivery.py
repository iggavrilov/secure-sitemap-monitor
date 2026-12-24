"""POST-only pinned HTTPS delivery to Slack slash-command response URLs."""

from __future__ import annotations

import json
import logging
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any
from urllib.parse import urlsplit

from urllib3.connection import HTTPSConnection
from urllib3.connectionpool import HTTPSConnectionPool
from urllib3.exceptions import ConnectTimeoutError, MaxRetryError, ReadTimeoutError, SSLError
from urllib3.util import Timeout

from secure_sitemap_monitor.errors import ErrorCategory, TransportError
from secure_sitemap_monitor.url_policy import Resolver, classify_address

logger = logging.getLogger(__name__)
_CALLBACK_HOST = "hooks.slack.com"
_MAX_REQUEST_BYTES = 8192


class DeliveryCode(StrEnum):
    DELIVERED = "delivered"
    INVALID_CALLBACK = "invalid_callback"
    DESTINATION_REJECTED = "destination_rejected"
    DNS_FAILURE = "dns_failure"
    DNS_CAPACITY = "dns_capacity"
    DEADLINE = "deadline"
    TLS_FAILURE = "tls_failure"
    CONNECT_FAILURE = "connect_failure"
    READ_FAILURE = "read_failure"
    REDIRECT = "redirect_rejected"
    HTTP_ERROR = "http_error"
    RATE_LIMITED = "rate_limited"
    RESPONSE_TOO_LARGE = "response_too_large"


@dataclass(frozen=True, slots=True)
class DeliveryResult:
    delivered: bool
    code: DeliveryCode
    status_code: int | None = None


@dataclass(frozen=True, slots=True)
class CallbackURL:
    value: str = field(repr=False)
    hostname: str = _CALLBACK_HOST


class CallbackPolicyError(ValueError):
    """Invalid or unsupported Slack response URL."""


def validate_callback_url(value: str) -> CallbackURL:
    """Accept only Slack's exact standard response host and command path shape."""
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        raise CallbackPolicyError from None
    if (
        parsed.scheme != "https"
        or parsed.hostname != _CALLBACK_HOST
        or value != value.strip()
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
        or parsed.netloc.lower() not in (_CALLBACK_HOST, f"{_CALLBACK_HOST}:443")
        or "?" in value
        or "#" in value
        or not _valid_command_path(parsed.path)
    ):
        raise CallbackPolicyError
    return CallbackURL(value)


def _valid_command_path(path: str) -> bool:
    if not path.isascii() or "\\" in path or "%" in path or any(ord(ch) < 32 for ch in path):
        return False
    parts = path.split("/")

    def allowed_segment(part: str) -> bool:
        return all(
            character.isascii() and (character.isalnum() or character in "._-")
            for character in part
        )

    return (
        len(parts) == 5
        and parts[0] == ""
        and parts[1] == "commands"
        and all(part and part not in (".", "..") and allowed_segment(part) for part in parts[2:])
    )


class _PinnedPostConnection(HTTPSConnection):
    """Dial only validated literals while urllib3 keeps host TLS identity."""

    def __init__(self, *args: Any, addresses: tuple[str, ...], **kwargs: Any) -> None:
        self._addresses = addresses
        super().__init__(*args, **kwargs)

    def _new_conn(self) -> socket.socket:
        last_error: OSError | None = None
        for address in self._addresses:
            try:
                classify_address(address)
                return socket.create_connection(
                    (address, self.port), self.timeout, self.source_address
                )
            except OSError as error:
                last_error = error
        raise OSError("validated Slack callback connection failed") from last_error


class _PinnedPostPool(HTTPSConnectionPool):
    ConnectionCls = _PinnedPostConnection


class SlackResponseDelivery:
    """Bounded single-attempt HTTPS POST client for response_url capabilities."""

    def __init__(
        self,
        *,
        connect_timeout: float = 2.0,
        read_timeout: float = 3.0,
        deadline_seconds: float = 5.0,
        max_response_bytes: int = 16_384,
        resolver: Resolver | None = None,
        address_validator: Callable[[str], object] = classify_address,
        pool_factory: Callable[..., HTTPSConnectionPool] | None = None,
        max_dns_workers: int = 2,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        if min(connect_timeout, read_timeout, deadline_seconds) <= 0:
            raise ValueError("delivery timeouts must be positive")
        if max_response_bytes < 1 or max_dns_workers < 1:
            raise ValueError("delivery resource limits must be positive")
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout
        self.deadline_seconds = deadline_seconds
        self.max_response_bytes = max_response_bytes
        self.resolver = resolver or socket.getaddrinfo
        self.address_validator = address_validator
        self.pool_factory = pool_factory or _PinnedPostPool
        self.monotonic = monotonic
        self._dns_slots = threading.BoundedSemaphore(max_dns_workers)

    def deliver(self, callback_url: str, payload: dict[str, object]) -> DeliveryResult:
        try:
            callback = validate_callback_url(callback_url)
        except (TypeError, CallbackPolicyError):
            return DeliveryResult(False, DeliveryCode.INVALID_CALLBACK)
        try:
            body = json.dumps(
                payload, ensure_ascii=True, separators=(",", ":"), allow_nan=False
            ).encode()
        except (TypeError, ValueError):
            return DeliveryResult(False, DeliveryCode.INVALID_CALLBACK)
        if len(body) > _MAX_REQUEST_BYTES:
            return DeliveryResult(False, DeliveryCode.RESPONSE_TOO_LARGE)
        start = self.monotonic()
        deadline = start + self.deadline_seconds
        try:
            answers = self._deadline_bound_resolver(deadline)(
                callback.hostname, 443, type=socket.SOCK_STREAM
            )
        except _DNSCapacityError:
            return DeliveryResult(False, DeliveryCode.DNS_CAPACITY)
        except _DNSDeadlineError:
            return DeliveryResult(False, DeliveryCode.DEADLINE)
        except TransportError as error:
            code = (
                DeliveryCode.DESTINATION_REJECTED
                if error.category is ErrorCategory.DESTINATION
                else DeliveryCode.DNS_FAILURE
            )
            return DeliveryResult(False, code)
        except OSError:
            return DeliveryResult(False, DeliveryCode.DNS_FAILURE)
        if not answers:
            return DeliveryResult(False, DeliveryCode.DNS_FAILURE)
        try:
            addresses = tuple(
                dict.fromkeys(str(self.address_validator(str(answer[4][0]))) for answer in answers)
            )
        except TransportError:
            return DeliveryResult(False, DeliveryCode.DESTINATION_REJECTED)
        remaining = deadline - self.monotonic()
        if remaining <= 0:
            return DeliveryResult(False, DeliveryCode.DEADLINE)
        pool = self.pool_factory(
            callback.hostname,
            port=443,
            addresses=addresses,
            cert_reqs="CERT_REQUIRED",
            maxsize=1,
            block=True,
        )
        response = None
        try:
            response = pool.urlopen(
                "POST",
                callback.value,
                body=body,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "Accept-Encoding": "identity",
                    "User-Agent": "sitemap-monitor-slack-adapter/0.1",
                },
                redirect=False,
                retries=False,
                preload_content=False,
                decode_content=False,
                timeout=Timeout(
                    connect=min(self.connect_timeout, remaining),
                    read=min(self.read_timeout, remaining),
                ),
            )
            if 300 <= response.status < 400:
                return DeliveryResult(False, DeliveryCode.REDIRECT, response.status)
            result_body = self._read_bounded(response, deadline)
            if result_body is None:
                return DeliveryResult(False, DeliveryCode.DEADLINE, response.status)
            if response.status == 429:
                return DeliveryResult(False, DeliveryCode.RATE_LIMITED, response.status)
            if not 200 <= response.status < 300:
                return DeliveryResult(False, DeliveryCode.HTTP_ERROR, response.status)
            return DeliveryResult(True, DeliveryCode.DELIVERED, response.status)
        except SSLError:
            return DeliveryResult(False, DeliveryCode.TLS_FAILURE)
        except ConnectTimeoutError:
            return DeliveryResult(False, DeliveryCode.DEADLINE)
        except ReadTimeoutError:
            return DeliveryResult(False, DeliveryCode.DEADLINE)
        except MaxRetryError:
            return DeliveryResult(False, DeliveryCode.CONNECT_FAILURE)
        except TransportError as error:
            if error.category is ErrorCategory.SIZE:
                return DeliveryResult(False, DeliveryCode.RESPONSE_TOO_LARGE)
            if error.category is ErrorCategory.DEADLINE:
                return DeliveryResult(False, DeliveryCode.DEADLINE)
            return DeliveryResult(False, DeliveryCode.READ_FAILURE)
        except OSError:
            return DeliveryResult(False, DeliveryCode.CONNECT_FAILURE)
        finally:
            if response is not None:
                response.close()
            pool.close()

    def _deadline_bound_resolver(self, deadline: float) -> Resolver:
        def resolve(
            host: str, port: int, *, type: int = socket.SOCK_STREAM
        ) -> list[tuple[int, int, int, str, tuple[Any, ...]]]:
            if not self._dns_slots.acquire(blocking=False):
                raise _DNSCapacityError
            finished = threading.Event()
            state: dict[str, object] = {}

            def lookup() -> None:
                try:
                    state["answers"] = self.resolver(host, port, type=type)
                except Exception as error:
                    state["error"] = error
                finally:
                    self._dns_slots.release()
                    finished.set()

            worker = threading.Thread(target=lookup, name="sitemap-slack-dns", daemon=True)
            try:
                worker.start()
            except RuntimeError:
                self._dns_slots.release()
                raise _DNSCapacityError from None
            remaining = deadline - self.monotonic()
            if remaining <= 0 or not finished.wait(remaining):
                raise _DNSDeadlineError
            error = state.get("error")
            if error is not None:
                if isinstance(error, (OSError, TransportError)):
                    raise error
                raise OSError("callback DNS resolution failed") from None
            answers = state.get("answers")
            if not isinstance(answers, list):
                raise OSError("callback DNS resolution failed")
            return answers

        return resolve

    def _read_bounded(self, response: Any, deadline: float) -> bytes | None:
        length = response.headers.get("content-length")
        if length is not None and (not length.isdigit() or int(length) > self.max_response_bytes):
            raise TransportError(ErrorCategory.SIZE, "callback response too large")
        chunks: list[bytes] = []
        total = 0
        while True:
            remaining = deadline - self.monotonic()
            if remaining <= 0:
                return None
            connection = getattr(response, "_connection", None)
            sock = getattr(connection, "sock", None)
            if sock is not None:
                sock.settimeout(min(self.read_timeout, remaining))
            chunk = response.read(
                min(4096, self.max_response_bytes + 1 - total), decode_content=False
            )
            if not chunk:
                return b"".join(chunks)
            total += len(chunk)
            if total > self.max_response_bytes:
                raise TransportError(ErrorCategory.SIZE, "callback response too large")
            chunks.append(chunk)


class _DNSCapacityError(OSError):
    pass


class _DNSDeadlineError(OSError):
    pass
