"""Measured parsing scalability and existing XML-boundary enforcement."""

from __future__ import annotations

import gc
import time
import tracemalloc

import pytest

from secure_sitemap_monitor.errors import ErrorCategory, TransportError
from secure_sitemap_monitor.sitemap import parse_sitemap
from tests.performance.conftest import process_resource_sample

pytestmark = pytest.mark.performance
MAX_DOCUMENT_BYTES = 5_000_000


def _document(count: int) -> tuple[bytes, int, int]:
    lines = ['<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    missing = invalid = 0
    for index in range(count):
        lines.append(f"<url><loc>https://scale.test/p/{index // 2}</loc>")
        if index % 13 == 0:
            missing += 1
        elif index % 17 == 0:
            lines.append("<lastmod>not-a-date</lastmod>")
            invalid += 1
        else:
            lines.append("<lastmod>2026-12-23</lastmod>")
        lines.append("</url>")
    lines.append("</urlset>")
    return "".join(lines).encode("utf-8"), missing, invalid


@pytest.mark.parametrize("entry_count", [100, 1_000, 10_000, 50_000])
def test_sitemap_parser_scales_within_existing_document_limit(
    entry_count: int, record_measurement
) -> None:
    data, expected_missing, expected_invalid = _document(entry_count)
    assert len(data) <= MAX_DOCUMENT_BYTES

    warmup = parse_sitemap(data, max_bytes=MAX_DOCUMENT_BYTES, max_entries=100_000)
    assert len(warmup.entries) == entry_count
    samples: list[dict[str, object]] = []
    for _ in range(3):
        gc.collect()
        tracemalloc.start()
        started_ns = time.perf_counter_ns()
        result = parse_sitemap(data, max_bytes=MAX_DOCUMENT_BYTES, max_entries=100_000)
        elapsed_seconds = (time.perf_counter_ns() - started_ns) / 1_000_000_000
        _current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        observed_missing = sum(
            entry.lastmod is None and entry.diagnostic is None for entry in result.entries
        )
        observed_invalid = sum(entry.diagnostic is not None for entry in result.entries)
        assert len(result.entries) == entry_count
        assert observed_missing == expected_missing
        assert observed_invalid == expected_invalid
        assert elapsed_seconds > 0
        samples.append(
            {
                "duration_seconds": elapsed_seconds,
                "entries_per_second": entry_count / elapsed_seconds,
                "traced_peak_bytes": peak,
            }
        )

    peaks = [int(sample["traced_peak_bytes"]) for sample in samples]
    if entry_count == 50_000:
        assert max(peaks) <= 256 * 1024 * 1024
    record_measurement(
        f"sitemap_parse_{entry_count}",
        {
            "entry_count": entry_count,
            "document_bytes": len(data),
            "warmups": 1,
            "sample_count": len(samples),
            "samples": samples,
            "expected_missing_timestamps": expected_missing,
            "expected_invalid_timestamps": expected_invalid,
            "process_resources_after": process_resource_sample(),
        },
    )


@pytest.mark.stress
def test_sitemap_entry_and_byte_limits_reject_oversized_workloads() -> None:
    sample, _, _ = _document(11)
    with pytest.raises(TransportError) as entry_error:
        parse_sitemap(sample, max_bytes=MAX_DOCUMENT_BYTES, max_entries=10)
    assert entry_error.value.category is ErrorCategory.SIZE

    with pytest.raises(TransportError) as byte_error:
        parse_sitemap(sample, max_bytes=len(sample) - 1, max_entries=100)
    assert byte_error.value.category is ErrorCategory.SIZE


@pytest.mark.stress
def test_sitemap_xml_nesting_limit_rejects_deep_workload() -> None:
    nested = b"<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>"
    nested += b"<url>" * 32 + b"</url>" * 32 + b"</urlset>"
    with pytest.raises(TransportError) as raised:
        parse_sitemap(nested, max_bytes=MAX_DOCUMENT_BYTES, max_entries=100, max_xml_depth=32)
    assert raised.value.category is ErrorCategory.SIZE
