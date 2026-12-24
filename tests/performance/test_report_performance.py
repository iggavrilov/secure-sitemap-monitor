"""Production report model, serialization and file-output measurements."""

from __future__ import annotations

import gc
import json
import time
import tracemalloc
from datetime import UTC, datetime

import pytest

from secure_sitemap_monitor.freshness import MonitorStatus
from secure_sitemap_monitor.monitor import Diagnostic, TargetResult
from secure_sitemap_monitor.reporting.console import render_console
from secure_sitemap_monitor.reporting.files import write_report
from secure_sitemap_monitor.reporting.html_report import render_html
from secure_sitemap_monitor.reporting.json_report import render_json
from secure_sitemap_monitor.reporting.models import build_report

pytestmark = pytest.mark.performance


def _results(target_count: int) -> tuple[tuple[TargetResult, ...], dict[str, str]]:
    now = datetime.now(UTC)
    diagnostics = tuple(
        Diagnostic(f"sample_{index}", f"Synthetic diagnostic {index} & safely <escaped>")
        for index in range(6)
    )
    results = tuple(
        TargetResult(
            target_id=f"target-{index:04d}",
            started_at=now,
            duration_seconds=0.001,
            status=MonitorStatus.FRESH,
            sitemap_documents_processed=1,
            sitemap_documents_skipped=0,
            request_attempts=1,
            url_entries=10,
            valid_timestamps=10,
            missing_timestamps=0,
            invalid_timestamps=0,
            future_timestamps=0,
            fresh_entries=10,
            stale_entries=0,
            duplicate_entries=0,
            newest_lastmod=now,
            oldest_lastmod=now,
            partial=False,
            diagnostics=diagnostics,
        )
        for index in range(target_count)
    )
    names = {
        item.target_id: f"Synthetic target {index} <script>blocked</script> & metrics"
        for index, item in enumerate(results)
    }
    return results, names


@pytest.mark.parametrize("target_count", [10, 500])
def test_production_report_pipeline_scales_and_preserves_output_safety(
    target_count: int,
    tmp_path,
    record_measurement,
) -> None:
    results, names = _results(target_count)
    started_at = datetime.now(UTC)

    def generate():
        report = build_report(
            results,
            names,
            started_at=started_at,
            run_id="phase055-synthetic-report",
        )
        console = render_console(report)
        serialized = render_json(report)
        html = render_html(report)
        assert report.summary.target_count == target_count
        assert json.loads(serialized)["summary"]["target_count"] == target_count
        assert "<script>" not in html.lower()
        assert "<script>blocked</script>" in serialized
        assert "&lt;script&gt;blocked&lt;/script&gt;" in html
        return report, console, serialized, html

    warmup = generate()
    assert f"Targets: {target_count}" in warmup[1]
    measured: list[dict[str, object]] = []
    final_outputs = None
    for _ in range(3):
        gc.collect()
        tracemalloc.start()
        began = time.perf_counter_ns()
        outputs = generate()
        duration = (time.perf_counter_ns() - began) / 1_000_000_000
        _current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        measured.append(
            {
                "duration_seconds": duration,
                "traced_peak_bytes": peak,
                "console_bytes": len(outputs[1].encode()),
                "json_bytes": len(outputs[2].encode()),
                "html_bytes": len(outputs[3].encode()),
            }
        )
        final_outputs = outputs

    assert final_outputs is not None
    output_files = []
    for file_format, contents in zip(("console", "json", "html"), final_outputs[1:], strict=True):
        path = tmp_path / f"{file_format}.out"
        began = time.perf_counter_ns()
        write_report(path, contents)
        output_files.append(
            {
                "format": file_format,
                "duration_seconds": (time.perf_counter_ns() - began) / 1_000_000_000,
                "bytes": path.stat().st_size,
            }
        )
    files = list(tmp_path.iterdir())
    assert len(files) == 3
    assert not any(path.name.startswith(".sitemap-report-") for path in files)
    record_measurement(
        f"report_pipeline_{target_count}_targets",
        {
            "target_count": target_count,
            "warmups": 1,
            "sample_count": len(measured),
            "render_samples": measured,
            "atomic_write_samples": output_files,
            "temporary_file_count_after_writes": 0,
        },
    )
