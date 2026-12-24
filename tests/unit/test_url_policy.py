"""Offline URL and resolved-address policy tests."""

import socket

import pytest

from secure_sitemap_monitor.errors import ErrorCategory, TransportError
from secure_sitemap_monitor.url_policy import (
    classify_address,
    resolve_public_addresses,
    validate_url_syntax,
)


@pytest.mark.parametrize("url", ["https://example.com/sitemap.xml", "https://8.8.8.8/map.xml"])
def test_valid_https_syntax(url: str) -> None:
    assert validate_url_syntax(url).port == 443


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "file:///x",
        "https://u:p@example.com",
        "https://example.com:444",
        "https://example.com#x",
        "https://127.1",
        "https://bad..host",
        "https://münich.example",
        "https://example.com:99999",
    ],
)
def test_rejects_unsafe_or_ambiguous_syntax(url: str) -> None:
    with pytest.raises(TransportError) as error:
        validate_url_syntax(url)
    assert error.value.category is ErrorCategory.DESTINATION
    assert url not in str(error.value)


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.1.2.3",
        "169.254.169.254",
        "::1",
        "fc00::1",
        "fe80::1",
        "ff02::1",
        "0.0.0.0",
        "::",
        "::ffff:127.0.0.1",
    ],
)
def test_rejects_non_public_addresses(address: str) -> None:
    with pytest.raises(TransportError):
        classify_address(address)


def test_public_ipv4_mapped_ipv6_is_normalized() -> None:
    assert str(classify_address("::ffff:8.8.8.8")) == "8.8.8.8"


def answer(address: str):
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    sockaddr = (address, 443, 0, 0) if family == socket.AF_INET6 else (address, 443)
    return [(family, socket.SOCK_STREAM, 6, "", sockaddr)]


def test_all_dns_answers_must_be_public() -> None:
    def mixed(*args, **kwargs):
        return answer("8.8.8.8") + answer("10.0.0.1")

    with pytest.raises(TransportError) as error:
        resolve_public_addresses("example.com", mixed)
    assert error.value.category is ErrorCategory.DESTINATION


def test_dns_failure_and_empty_answers_fail_closed() -> None:
    def fail(*args, **kwargs):
        raise socket.gaierror("private detail")

    for resolver in (fail, lambda *args, **kwargs: []):
        with pytest.raises(TransportError) as error:
            resolve_public_addresses("example.com", resolver)
        assert error.value.category is ErrorCategory.DNS
        assert "private detail" not in str(error.value)


def test_duplicate_dns_answers_are_deduplicated() -> None:
    def duplicate(*args, **kwargs):
        return answer("8.8.8.8") + answer("8.8.8.8")

    assert resolve_public_addresses("example.com", duplicate) == ("8.8.8.8",)
