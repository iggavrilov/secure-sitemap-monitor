"""Syntactic and DNS destination policy for outbound HTTPS requests."""

from __future__ import annotations

import ipaddress
import re
import socket
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from secure_sitemap_monitor.errors import ErrorCategory, TransportError

Resolver = Callable[..., list[tuple[int, int, int, str, tuple[Any, ...]]]]
_LABEL = re.compile(r"^[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$")


@dataclass(frozen=True, slots=True)
class ValidatedURL:
    url: str
    hostname: str
    port: int


def validate_url_syntax(value: str) -> ValidatedURL:
    """Require an unambiguous HTTPS URL; this makes no network request."""
    if not isinstance(value, str) or not value or value != value.strip():
        raise TransportError(ErrorCategory.DESTINATION, "target URL is malformed")
    try:
        parsed = urlsplit(value)
        port = parsed.port or 443
    except ValueError:
        raise TransportError(ErrorCategory.DESTINATION, "target URL is malformed") from None
    host = parsed.hostname
    if (
        parsed.scheme != "https"
        or not host
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise TransportError(ErrorCategory.DESTINATION, "target must be HTTPS without credentials")
    if parsed.fragment or port != 443:
        raise TransportError(
            ErrorCategory.DESTINATION, "target URL uses a disallowed fragment or port"
        )
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if (
            not host.isascii()
            or host.endswith(".")
            or any(not _LABEL.fullmatch(part) for part in host.split("."))
        ):
            raise TransportError(
                ErrorCategory.DESTINATION, "target hostname is ambiguous or malformed"
            ) from None
        if host.replace(".", "").isdigit():
            raise TransportError(
                ErrorCategory.DESTINATION, "numeric hostname representation is disallowed"
            ) from None
    return ValidatedURL(value, host.lower(), port)


def classify_address(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """Parse and require a globally routable unicast address."""
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        raise TransportError(ErrorCategory.DNS, "DNS returned an invalid address") from None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    if (
        not address.is_global
        or address.is_multicast
        or address.is_unspecified
        or address.is_reserved
    ):
        raise TransportError(ErrorCategory.DESTINATION, "target resolves to a prohibited network")
    return address


def resolve_public_addresses(host: str, resolver: Resolver | None = None) -> tuple[str, ...]:
    """Resolve all answers and fail closed if any answer is not public."""
    try:
        answers = (resolver or socket.getaddrinfo)(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        raise TransportError(ErrorCategory.DNS, "target DNS resolution failed") from None
    if not answers:
        raise TransportError(ErrorCategory.DNS, "target DNS resolution returned no addresses")
    addresses: list[str] = []
    for answer in answers:
        sockaddr = answer[4]
        address = classify_address(str(sockaddr[0]))
        addresses.append(str(address))
    return tuple(dict.fromkeys(addresses))
