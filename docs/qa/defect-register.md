# Consolidated Phase 05 Defect Register

The register preserves the six identifiers already recorded in Phase 05 reports. It adds no retrospective defect IDs. Five findings were corrected and have regression coverage; `NET-08-D1` remains PARTIAL because the Python runtime cannot cancel an in-flight operating-system resolver call.

| ID | Discovery | Requirement | Severity recorded | Reproduction / expected / actual | Root cause | Corrective action and regression | Status / evidence |
|---|---|---|---|---|---|---|---|
| NET-08-D1 | 05.1 | NET-08 | Not assigned in source; requirement P0 | Stall `getaddrinfo`; caller should return by deadline and future calls should remain available. Initially the synchronous resolver could outlive timeout accounting. Current caller timeout and four-slot cap work, but a blocked OS call remains in its daemon slot until it returns. | Python cannot forcibly cancel the OS resolver call. | Added four fixed daemon resolver slots, caller-side deadline, fail-closed saturation, and timeout/recovery tests. Phase 05.5/05.6 tests saturate all four synthetic slots, reject 100 more calls, and confirm recovery only after release. | PARTIAL / `[Phase 05.1](phase05-01-http-tls-integration.md)`, `[Phase 05.5](phase05-05-performance-reliability.md)`, `reports/qa/phase056-performance-stress.xml` |
| NET-07-D1 | 05.1 | NET-07 | Not assigned in source; requirement P0 | Serve a response in small delayed chunks; expected one operation deadline. Repeated `response.read(amt)` operations could exceed it. | Repeated underlying reads renewed socket timeout instead of using remaining operation budget. | One underlying read per loop; reset socket timeout from remaining deadline. Slow-stream, delayed-header, and TLS-timeout regressions. | RESOLVED / `[Phase 05.1](phase05-01-http-tls-integration.md)` |
| NET-01-D1 | 05.1 | NET-01 | Not assigned in source; requirement P0 | Connect to a controlled non-TLS peer; expected TLS failure with one attempt. It was classified as a generic interrupted response. | Connection/handshake failures were not distinguished from post-response framing errors. | Refined transport classification. `test_non_tls_peer_is_a_permanent_tls_failure` and TLS integration regressions verify classification and no retry. | RESOLVED / `[Phase 05.1](phase05-01-http-tls-integration.md)` |
| MON-04-D1 | 05.2 | MON-04, MON-05 | Medium | Return a response-size or overall-deadline transport error; expected `LIMIT_EXCEEDED`. Actual status was `FETCH_ERROR`. | Monitor recognized limit failures by the word “budget” instead of transport error category. | Map `ErrorCategory.SIZE` and `ErrorCategory.DEADLINE` directly to `LIMIT_EXCEEDED`. Size, deadline, redirect, concurrent-budget, and shared-deadline E2E regressions. | RESOLVED / `[Phase 05.2](phase05-02-end-to-end-monitoring.md)` |
| HTML-04-D1 | 05.3 | HTML-04 | Serious | Run axe on a failed dashboard; expected status contrast meeting the intended accessibility threshold. Red text on the dark hero measured 1.71:1. | Failed badge inherited a low-contrast red foreground on navy. | Hero badges now use white text and border. Axe and semantic-structure tests pass in Chromium, Firefox, and WebKit. | RESOLVED / `[Phase 05.3](phase05-03-playwright-dashboard.md)`; automated scan evidence in `reports/qa/phase056-browser-*.xml`. |
| HTML-03-D1 | 05.3 | HTML-03 | Medium | Render an unbroken 960-character diagnostic at 320 px; expected no page-level horizontal overflow. Actual document width reached 8,169 px. | Long diagnostic text lacked overflow wrapping. | Add `overflow-wrap: anywhere`; responsive tests cover 320 × 700 and all wider viewports in three engines. | RESOLVED / `[Phase 05.3](phase05-03-playwright-dashboard.md)`; the captured pre-fix trace is `reports/browser/evidence/responsive-overflow-before-trace.zip`. The two similarly named before/after PNGs are byte-identical and are not independent comparative evidence. |

## Defect totals

- Recorded identifiers: 6.
- Resolved: 5.
- Partial: 1 (`NET-08-D1`).
- Failed/unresolved product behavior beyond NET-08: 0 identified by the Phase 05 evidence.

The duplicated responsive PNG pair is an evidence-quality limitation, not a newly identified product defect. The retained Playwright trace contains pre-fix HTML and a 320 × 700 screencast frame; no distinct archived screenshot was found for the historical accessibility violation. The current fixes are verified by tests, not by that PNG pair.

## Phase 06.4 test reliability

| ID | Severity | Cause and resolution | Status |
|---|---|---|---|
| PERF-06.4-D1 | Medium | Five performance cases used a fixed date for fresh sitemap entries. Generate current UTC timestamps in the monitoring and DNS fixtures. The corrected profile passed. | Resolved |
| PERF-06.4-D2 | Medium | A replay burst signed each request with a new timestamp and could create distinct fingerprints. Reuse one signed header set for the burst. The corrected profile passed. | Resolved |

The [final CI report](../ci/phase06-final-ci-report.md) records the local evidence and remaining limitations.
