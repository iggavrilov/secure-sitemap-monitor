"""Offline sitemap structure, security, and timestamp tests."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from secure_sitemap_monitor.errors import ErrorCategory, TransportError
from secure_sitemap_monitor.freshness import MonitorStatus, entry_status
from secure_sitemap_monitor.sitemap import (
    LastmodPrecision,
    SitemapKind,
    parse_lastmod,
    parse_sitemap,
)

FIXTURES = Path(__file__).parents[1] / "fixtures"


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def test_urlset_index_empty_and_extensions() -> None:
    parsed = parse_sitemap(fixture("urlset_fresh.xml"), max_bytes=10_000, max_entries=10)
    assert parsed.kind is SitemapKind.URLSET
    assert len(parsed.entries) == 2
    assert parsed.entries[0].lastmod is not None
    assert parsed.entries[0].lastmod.precision is LastmodPrecision.INSTANT
    index = parse_sitemap(fixture("index.xml"), max_bytes=10_000, max_entries=10)
    assert index.kind is SitemapKind.INDEX and len(index.entries) == 2
    assert parse_sitemap(fixture("urlset_empty.xml"), max_bytes=1000, max_entries=10).entries == ()
    assert len(parse_sitemap(fixture("extension.xml"), max_bytes=1000, max_entries=10).entries) == 1


@pytest.mark.parametrize(
    "name", ["wrong_namespace.xml", "wrong_root.xml", "malformed.xml", "doctype.xml"]
)
def test_rejects_invalid_roots_and_xml(name: str) -> None:
    with pytest.raises(TransportError):
        parse_sitemap(fixture(name), max_bytes=10_000, max_entries=20)


def test_rejects_empty_oversized_entry_and_bad_structure() -> None:
    for data, limit in [(b"", 100), (fixture("urlset_fresh.xml"), 10)]:
        with pytest.raises(TransportError):
            parse_sitemap(data, max_bytes=limit, max_entries=10)
    with pytest.raises(TransportError) as error:
        parse_sitemap(fixture("urlset_fresh.xml"), max_bytes=10_000, max_entries=1)
    assert error.value.category is ErrorCategory.SIZE
    with pytest.raises(TransportError):
        parse_sitemap(
            b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><lastmod>x</lastmod></url></urlset>',
            max_bytes=1000,
            max_entries=2,
        )


@pytest.mark.parametrize(
    "xml",
    [
        b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url></url></urlset>',
        b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://example.com/a</loc><loc>https://example.com/b</loc></url></urlset>',
        b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://example.com/a</loc><lastmod>2025-01-01</lastmod><lastmod>2025-01-02</lastmod></url></urlset>',
        b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://example.com/a</loc><unknown>bad</unknown></url></urlset>',
    ],
)
def test_rejects_missing_duplicate_and_unexpected_elements(xml: bytes) -> None:
    with pytest.raises(TransportError):
        parse_sitemap(xml, max_bytes=1000, max_entries=5)


def test_unsupported_encoding_rejected() -> None:
    data = fixture("unsupported_encoding.xml")
    with pytest.raises(TransportError):
        parse_sitemap(data, max_bytes=1000, max_entries=5)


def test_xml_nesting_depth_is_bounded() -> None:
    xml = b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://example.com/a</loc></url></urlset>'
    with pytest.raises(TransportError) as error:
        parse_sitemap(xml, max_bytes=1000, max_entries=5, max_xml_depth=2)
    assert error.value.category is ErrorCategory.SIZE


@pytest.mark.parametrize(
    "location",
    [
        "/relative.xml",
        "ftp://example.com/x",
        "https://user:pass@example.com/x",
        "https://example.com:bad/x",
        "https://example.com/a b",
    ],
)
def test_invalid_sitemap_location_rejected(location: str) -> None:
    xml = f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{location}</loc></url></urlset>'.encode()
    with pytest.raises(TransportError):
        parse_sitemap(xml, max_bytes=1000, max_entries=5)


@pytest.mark.parametrize(
    "value,precision",
    [
        ("2024-02-29", LastmodPrecision.DATE),
        ("2025-01-01T00:00:00Z", LastmodPrecision.INSTANT),
        ("2025-01-01T02:00:00+02:00", LastmodPrecision.INSTANT),
        ("2025-01-01T00:00:00.123Z", LastmodPrecision.INSTANT),
    ],
)
def test_timestamp_formats_normalize_to_utc(value, precision) -> None:
    parsed = parse_lastmod(value)
    assert parsed.precision is precision
    assert parsed.value.tzinfo == UTC


@pytest.mark.parametrize("value", ["2025-02-29", "2025-01-01T00:00:00", "yesterday", ""])
def test_invalid_or_naive_timestamps(value: str) -> None:
    with pytest.raises(ValueError):
        parse_lastmod(value)


def test_freshness_boundary_missing_invalid_future() -> None:
    now = datetime(2025, 1, 2, tzinfo=UTC)
    parsed = parse_lastmod("2025-01-01T00:00:00Z")
    assert entry_status(parsed, None, now=now, threshold=timedelta(days=1)) is MonitorStatus.FRESH
    assert (
        entry_status(parsed, None, now=now, threshold=timedelta(days=1, seconds=-1))
        is MonitorStatus.STALE
    )
    assert (
        entry_status(None, None, now=now, threshold=timedelta(days=1))
        is MonitorStatus.MISSING_LASTMOD
    )
    assert (
        entry_status(None, "invalid_lastmod", now=now, threshold=timedelta(days=1))
        is MonitorStatus.INVALID_LASTMOD
    )
    assert (
        entry_status(
            parse_lastmod("2025-01-03T00:00:00Z"),
            None,
            now=now,
            threshold=timedelta(days=4),
        )
        is MonitorStatus.FUTURE_LASTMOD
    )
