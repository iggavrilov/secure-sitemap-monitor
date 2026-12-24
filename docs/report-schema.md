# Report schema 1.0

`run --format json` and `demo --format json` emit one UTF-8 JSON document. Object keys are sorted in the serialized output; `targets` are sorted by `target_id`.

## Top-level fields

| Field | Type | Meaning |
|---|---|---|
| `schema_version` | string | Report contract version, currently `1.0` |
| `application_version` | string | Package version |
| `run_id` | string | Unique run identifier; stable demo identifier in demo mode |
| `started_at`, `generated_at` | string | UTC ISO 8601 timestamps ending in `Z` |
| `duration_seconds` | number | Non-negative aggregate target processing duration |
| `status` | enum | `HEALTHY`, `WARNING`, or `FAILED` |
| `demonstration` | boolean | Whether values are synthetic demonstration data |
| `summary` | object | Target, sitemap, URL, freshness, duplicate, and request totals |
| `targets` | array | Per-target status and metrics |

Target objects include a stable identifier and display name, status, duration, sitemap document counts, URL and timestamp counts, newest/oldest timestamps, partial-result flag, and safe diagnostics (`code`, `message`). Missing timestamps are JSON `null`. Date-only `lastmod` values are represented by the engine as UTC midnight and serialize as an ISO 8601 timestamp; enum values use their uppercase string names. Non-finite numbers are rejected.

Sensitive query and fragment values are removed from URL-like report text. Raw response bodies, headers, credentials, and callback URLs are not report fields.

## Synthetic example

```json
{
  "application_version": "0.1.0.dev0",
  "demonstration": true,
  "duration_seconds": 0.01,
  "generated_at": "2025-01-02T12:00:00Z",
  "run_id": "demo-20250102T120000Z",
  "schema_version": "1.0",
  "started_at": "2025-01-02T12:00:00Z",
  "status": "FAILED",
  "summary": {
    "target_count": 5,
    "healthy_targets": 2,
    "warning_targets": 2,
    "failed_targets": 1,
    "sitemap_documents": 4,
    "url_entries": 5,
    "fresh_entries": 3,
    "stale_entries": 1,
    "missing_lastmod": 1,
    "invalid_lastmod": 0,
    "future_lastmod": 0,
    "duplicate_urls": 1,
    "request_attempts": 5
  },
  "targets": []
}
```

The example is abbreviated: a real report contains all selected target objects. Counts shown here illustrate the shape only; use emitted report values as authoritative.
