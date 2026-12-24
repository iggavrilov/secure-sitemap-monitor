"""Hardened parser for standard sitemap URL sets and indexes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from enum import StrEnum
from io import BytesIO
from urllib.parse import urlsplit

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from secure_sitemap_monitor.errors import ErrorCategory, TransportError

NAMESPACE = "http://www.sitemaps.org/schemas/sitemap/0.9"
NS = f"{{{NAMESPACE}}}"


class SitemapKind(StrEnum):
    URLSET = "urlset"
    INDEX = "sitemapindex"


class LastmodPrecision(StrEnum):
    DATE = "date"
    INSTANT = "instant"


@dataclass(frozen=True, slots=True)
class ParsedLastmod:
    value: datetime
    precision: LastmodPrecision


@dataclass(frozen=True, slots=True)
class SitemapEntry:
    location: str
    lastmod: ParsedLastmod | None
    lastmod_raw: str | None
    diagnostic: str | None


@dataclass(frozen=True, slots=True)
class SitemapDocument:
    kind: SitemapKind
    entries: tuple[SitemapEntry, ...]


def parse_lastmod(value: str) -> ParsedLastmod:
    """Parse sitemap dates and timezone-aware instants; naive datetimes are invalid."""
    candidate = value.strip()
    try:
        if len(candidate) == 10:
            parsed_date = date.fromisoformat(candidate)
            return ParsedLastmod(
                datetime.combine(parsed_date, time.min, tzinfo=UTC), LastmodPrecision.DATE
            )
        normalized = candidate[:-1] + "+00:00" if candidate.endswith(("Z", "z")) else candidate
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        raise ValueError("invalid_lastmod") from None
    if parsed.tzinfo is None:
        raise ValueError("naive_lastmod")
    return ParsedLastmod(parsed.astimezone(UTC), LastmodPrecision.INSTANT)


def parse_sitemap(
    data: bytes, *, max_bytes: int, max_entries: int, max_xml_depth: int = 32
) -> SitemapDocument:
    """Parse bounded XML without DTDs, entities, external retrieval or XSD lookup."""
    if not data:
        raise TransportError(ErrorCategory.TRANSPORT, "sitemap document is empty")
    if len(data) > max_bytes:
        raise TransportError(ErrorCategory.SIZE, "sitemap document exceeds parser size limit")
    try:
        depth = 0
        for event, _element in ElementTree.iterparse(
            BytesIO(data),
            events=("start", "end"),
            forbid_dtd=True,
            forbid_entities=True,
            forbid_external=True,
        ):
            if event == "start":
                depth += 1
                if depth > max_xml_depth:
                    raise TransportError(ErrorCategory.SIZE, "XML nesting depth limit exceeded")
            else:
                depth -= 1
                _element.clear()
        root = ElementTree.fromstring(
            data, forbid_dtd=True, forbid_entities=True, forbid_external=True
        )
    except TransportError:
        raise
    except DefusedXmlException:
        raise TransportError(ErrorCategory.TRANSPORT, "prohibited XML construct rejected") from None
    except (ElementTree.ParseError, ValueError, LookupError):
        raise TransportError(
            ErrorCategory.TRANSPORT, "sitemap XML is malformed or encoding is unsupported"
        ) from None
    if root.tag not in (f"{NS}urlset", f"{NS}sitemapindex"):
        raise TransportError(ErrorCategory.TRANSPORT, "unsupported sitemap root or namespace")
    kind = SitemapKind.URLSET if root.tag == f"{NS}urlset" else SitemapKind.INDEX
    expected = f"{NS}url" if kind is SitemapKind.URLSET else f"{NS}sitemap"
    allowed = {f"{NS}loc", f"{NS}lastmod"}
    if kind is SitemapKind.URLSET:
        allowed.update({f"{NS}changefreq", f"{NS}priority"})
    entries: list[SitemapEntry] = []
    for item in root:
        if item.tag != expected:
            if item.tag.startswith("{") and not item.tag.startswith(NS):
                continue
            raise TransportError(ErrorCategory.TRANSPORT, "unexpected sitemap structure")
        if len(entries) >= max_entries:
            raise TransportError(ErrorCategory.SIZE, "sitemap entry limit exceeded")
        locations = [child for child in item if child.tag == f"{NS}loc"]
        lastmods = [child for child in item if child.tag == f"{NS}lastmod"]
        if len(locations) != 1:
            raise TransportError(
                ErrorCategory.TRANSPORT, "sitemap entry must contain exactly one loc"
            )
        if len(lastmods) > 1:
            raise TransportError(
                ErrorCategory.TRANSPORT, "sitemap entry contains duplicate lastmod"
            )
        if any(
            child.tag not in allowed
            and not (child.tag.startswith("{") and not child.tag.startswith(NS))
            for child in item
        ):
            raise TransportError(ErrorCategory.TRANSPORT, "unexpected sitemap entry element")
        location = (locations[0].text or "").strip()
        if not location:
            raise TransportError(ErrorCategory.TRANSPORT, "sitemap location is empty")
        _validate_location(location)
        parsed_lastmod = None
        raw_lastmod = None
        diagnostic = None
        if lastmods:
            raw_lastmod = (lastmods[0].text or "").strip()
            if raw_lastmod:
                try:
                    parsed_lastmod = parse_lastmod(raw_lastmod)
                except ValueError as error:
                    diagnostic = str(error)
            else:
                diagnostic = "invalid_lastmod"
        entries.append(SitemapEntry(location, parsed_lastmod, raw_lastmod, diagnostic))
    return SitemapDocument(kind, tuple(entries))


def _validate_location(value: str) -> None:
    """Require an absolute HTTP(S) location without credentials or control whitespace."""
    if any(character.isspace() or ord(character) < 32 for character in value):
        raise TransportError(ErrorCategory.TRANSPORT, "sitemap location syntax is invalid")
    try:
        parsed = urlsplit(value)
        _ = parsed.port
    except ValueError:
        raise TransportError(
            ErrorCategory.TRANSPORT, "sitemap location syntax is invalid"
        ) from None
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise TransportError(ErrorCategory.TRANSPORT, "sitemap location syntax is invalid")
