# Portfolio Evidence Inventory for Phase 07

This inventory points to evidence already produced. Generated artifacts remain under ignored `reports/` and are not included in local commits. Paths are repository-relative; no credentials or personal machine paths are listed.

| Evidence area | Actual artifact paths | Candidate use / limitation |
|---|---|---|
| Dashboard screenshots, desktop/mobile | `reports/browser/screenshots/chromium-desktop.png`; `chromium-mobile.png`; `firefox-desktop.png`; `firefox-mobile.png`; `webkit-desktop.png`; `webkit-mobile.png` | Actual production-rendered synthetic dashboard screenshots at 1440 × 900 and 390 × 844. |
| Tablet and narrow screenshots | `reports/browser/screenshots/{chromium,firefox,webkit}-tablet.png`; `...-narrow.png` | Actual 768 × 1024 and 320 × 700 viewport screenshots. |
| Responsive defect before/after | `reports/browser/evidence/responsive-overflow-before-trace.zip`; `reports/browser/evidence/responsive-overflow-before-320.png`; `reports/browser/evidence/responsive-after-320.png` | Trace contains pre-fix HTML without `overflow-wrap: anywhere` and a 320 × 700 screencast. The two PNG files have identical SHA-256 `3c2e5d0b2574bab9a7369a564035a977cdb45d275d0144ab9beca9a20e954dd9`; they are not independent before/after screenshots. |
| Accessibility defect | `docs/qa/phase05-03-playwright-dashboard.md` (1.71:1 failed badge contrast and correction); `tests/browser/test_dashboard_accessibility.py`; `reports/qa/phase056-browser-{chromium,firefox,webkit}.xml` | Textual measurement and regression cases are available. No distinct archived image/trace of the original contrast failure was found. |
| Playwright traces and print | `reports/browser/evidence/responsive-overflow-before-trace.zip`; `reports/browser/print-preview.pdf` | Trace can illustrate the responsive defect; PDF is Chromium print-media output, not a physical print result. |
| HTTP/TLS integration | `reports/qa/phase056-default.xml`; `docs/qa/phase05-01-http-tls-integration.md`; `docs/qa/phase05-02-end-to-end-monitoring.md` | Final full regression includes controlled TLS, pinning, retry, size/deadline, and E2E cases. All receivers are local synthetic fixtures. |
| Slack replay/callback | `reports/qa/phase056-default.xml`; `reports/qa/phase056-performance-stress.xml`; `docs/qa/phase05-04-slack-integration.md` | Includes concurrent replay, rate/queue, lifecycle, actual local signed HTTP and pinned local TLS callbacks. No real Slack endpoint was used. |
| Performance and soak | `reports/performance/run-1.json`, `run-2.json`, `run-3.json`, `soak.json` (Phase 05.5); `reports/performance/phase056-final-profile.json`, `phase056-soak.json` | Raw measurements, synthetic input sizes, latency, worker/queue and traced-memory observations. Process RSS and OS handle readings are null/unavailable. |
| Coverage | `reports/qa/phase056-coverage.xml`; `reports/qa/phase056-coverage.json`; `reports/qa/phase056-default.xml` | 96.63% statement, 91.85% branch, and 95.62% combined branch-aware coverage. Every production module is at least 90%. |
| Traceability | `docs/qa/requirements-traceability-matrix.md`; `reports/qa/phase056-collection.txt` | Forty existing requirement IDs, status totals, and actual collection accounting. |
| Defect management | `docs/qa/defect-register.md`; historical phase reports | Six original identifiers: five resolved, one partial (`NET-08-D1`). |

The Playwright artifacts are useful for explaining local responsive, accessibility, and security testing. They are not evidence of physical-device behavior, manual accessibility conformance, production traffic, or a penetration test. Do not describe the duplicate PNGs as a before/after comparison.
