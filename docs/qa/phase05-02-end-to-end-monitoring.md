# Phase 05.2 End-to-End Monitoring Report

> Historical verification used the development naming. Commands and module paths are adapted to this publication candidate.

Date: 2026-12-23. Baseline: `private-development-checkpoint` on `main`.

## Scope and architecture

The new `tests/e2e/` suite executes `cli.main`, the TOML loader, target selection, production `execution.run_targets`, `SitemapMonitor.monitor_target`, `SecureHTTPClient`, the pinned urllib3 connection, TLS verification, `parse_sitemap`, `build_report`, and console/JSON/HTML output. The test wrapper supplies an actual configured `SecureHTTPClient` to `run_targets`; it does not stub the engine or parser. A small monitor subclass injects a fixed UTC clock so timestamp expectations do not depend on wall time.

The Phase 05.1 loopback HTTPS server now supports exact request-path routes, route response sequences, active-handler peak counts and request-order records. Tests bind only loopback IPv4 on ephemeral ports. Test dependencies are scoped to the synthetic host and ephemeral port: a local DNS resolver, local destination-policy function, and temporary `trustme` CA trust. The production private-network policy was not changed. An autouse E2E guard rejects non-loopback sockets and system hostname DNS. Synthetic page URLs are counted by the real monitor but are never fetched.

The actual monitoring CLI was verified in-process because test-only transport dependencies cannot safely be propagated to a child process. A subprocess smoke test verified `python -m secure_sitemap_monitor.cli --version`; no black-box subprocess monitoring request was made.

## Scenario inventory and independent results

- Healthy nested run: root index → nested index → two URL sets; repeated sitemap reference skipped; four documents, four page entries, four fresh timestamps, one duplicate page, four request attempts, no diagnostics, `HEALTHY`, exit 0. The date-only entry was exactly 24 hours old and remained fresh at the configured 24-hour boundary. Offset and UTC timestamps normalized to the same expected instant.
- Selection: all-target run in configuration order, output targets sorted by identifier, single-target selection, unknown target and malformed configuration. No network request occurred after selection/config errors. The synthetic server's request list was checked independently.
- Timestamp results: exact-threshold fresh, stale, missing, invalid and future values. The report counted one of each relevant freshness class and returned exit 1 rather than a false healthy result.
- Partial results: simultaneous successful and 404, 429 or 500 targets preserved the successful target while reporting the failed target and exit 1. Other failure cases covered malformed XML, unsupported namespace, empty document, oversized Content-Length, unsupported Content-Encoding, untrusted TLS, cross-origin child rejection, depth limit, sitemap count limit, and request budget exhaustion.
- Traversal: nested depth, repeated sitemap references, a cyclic root reference, duplicate page locations, deterministic output ordering and separate page/index timestamp handling. Server-side paths corroborated document and attempt counters.
- Budgets: a DNS failure followed by success consumed two application attempts but produced one socket request; DNS retry exhaustion consumed the configured three attempts and produced zero socket requests. A redirect with a one-attempt budget made one server request and did not reach its redirect destination. A shared two-target budget and a concurrent traversal budget stopped at their configured limits. Application attempt counts and server-received requests were asserted separately.
- Concurrency: six delayed child documents completed with global concurrency four and per-host concurrency two. Independent server instrumentation observed more than one active handler, no more than two for the host, and zero active handlers after completion. A concurrent request-budget test also stopped at three attempts.
- Deadline: a 0.30 s overall monitoring deadline covered a delayed root plus a delayed child. The run returned a limit result, preserved the first document, and stopped within the test's 0.50 s tolerance. NET-08 DNS cancellation is not inferred from this socket/deadline result.
- Reports and security: console, JSON and HTML were rendered from the same captured `RunReport` as well as exercised through the CLI's three format choices. Independently calculated counts matched each format. HTML was parsed with the standard-library `HTMLParser`; script-like display text was escaped, a sensitive query value was redacted, no script or external asset was present, and UTF-8 Unicode survived. Existing-output refusal, `--force` replacement and temporary-file cleanup were checked.
- Exit codes: healthy 0; completed warnings/failures 1; invalid config/unknown target 2; report write failure 3. Keyboard interruption 130 remains covered by the existing unit suite. The demo's intentional exit 1 is not treated as an unexpected failure.

## Defect register

| ID | Requirement | Severity | Expected / actual and root cause | Correction and status |
| --- | --- | --- | --- | --- |
| MON-04-D1 | MON-04, MON-05 | Medium | Expected response-size and overall-deadline failures to be monitoring limit results. Actual monitor status was `FETCH_ERROR`, because it recognized only the text “budget” when mapping transport failures. | Map `ErrorCategory.SIZE` and `ErrorCategory.DEADLINE` directly to `LIMIT_EXCEEDED`. E2E regressions cover response-size, redirect budget, concurrent budget and shared deadline. RESOLVED. |

Phase 05.1 defects remain as recorded in its report: NET-07-D1 and NET-01-D1 resolved; NET-08-D1 remains partial. No additional architectural blocker was found.

## Coverage and quality

The 18 new behavioral tests in `tests/unit/test_http_client_coverage.py` exercise resolver worker start failure, timeout and slot recovery, invalid internal resolver results, `MaxRetryError` reason mappings, response/socket timeout setup, response and pool cleanup, TCP/TLS timeout mapping and retry deadline behavior. They restored coverage without exclusions or lower thresholds.

The final full regression run collected 309 tests: 309 passed, zero failed, zero skipped. Overall branch-aware coverage was 95.35%. Critical module coverage was: HTTP client 98%, monitor 96%, URL policy 95%, CLI 94%, sitemap parser 94%, configuration 93%, execution 100%, report model 96%, JSON renderer 90%, HTML renderer 100%, console renderer 100%, Slack app 90%, and Slack delivery 95%. All measured source modules were at least 90%.

The E2E suite passed 22/22 tests in each of three consecutive runs, with zero failures and skips; durations were 5.66 s, 6.07 s and 4.15 s. A final E2E rerun passed 22/22 in 6.19 s. The existing Phase 05.1 integration suite was rerun separately and passed 35/35 with zero skips in 5.73 s; a final rerun passed 35/35 in 6.80 s. No long-term reliability claim is implied by these bounded runs.

## NET-08 and Phase 05.5 requirements

NET-08 remains PARTIAL. The caller has a bounded wait and no more than four resolver workers may be in flight. An OS `getaddrinfo` call cannot be cancelled reliably; a stalled call can occupy one slot until it returns, and saturation makes later DNS attempts fail closed. Phase 05.2 added bounded end-to-end retry/deadline checks and a unit regression showing a slot becomes reusable after a synthetic resolver returns. It does not claim cancellation or long-running availability.

The Phase 05.5 investigation must verify:

1. Saturation at all four resolver slots and fail-closed behavior for additional callers.
2. Repeated DNS timeout behavior and whether stalled calls accumulate to sustained saturation.
3. Slot recovery and successful lookup after each stalled call eventually returns.
4. Shutdown behavior while resolver workers remain blocked and after they complete.
5. Long-running monitor availability and effects of repeated slot exhaustion.
6. Whether a different bounded resolver architecture is justified, including its cancellation, queue and shutdown tradeoffs. Any major redesign requires separate authorization.

## Dependency, security and remaining scope

No dependency was added in Phase 05.2. The lock still matches 56 installed third-party distributions. `pip check` reported no broken requirements. PyPI and OSV `pip-audit` runs found no known vulnerabilities; each skipped only the unpublished editable project. A no-isolation build produced the sdist and wheel in the system temporary directory. Ruff check and format passed for all 67 Python files, and strict mypy passed for all 28 source files. CLI help, version and example-config validation passed.

The protected original remained unchanged: its 2,294-record filesystem inventory exactly matched the Phase 05.2 starting snapshot (SHA-256 `56f8e7c2a2ee99552d3ff0da863b2ebcd2587846cb5d1036b81e8ef5fa04cdd5`). `app.py` and `protected reference script` retained their Phase 05.1 SHA-256 values `79EFF4C85C37D5585B088B8BB9A5872D5DB0A4826BEE6EDE629D87FB94AAFAD8` and `4A47E2E462FAC8F0137E5E56DB610A672875C7FBB90D715FB9993C72805083CC`. Gitleaks staged, history and tracked-snapshot scans found no leaks.

No public target, Slack endpoint, proxy or public listener was used. Playwright was not installed. Browser layout/accessibility/print/network inspection belongs to Phase 05.3. Long-duration performance/stress work remains out of scope. Live production verification was not performed.
