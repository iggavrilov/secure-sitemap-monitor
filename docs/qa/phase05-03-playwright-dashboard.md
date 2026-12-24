# Phase 05.3 Playwright Dashboard Verification

> Historical verification used the development naming. Commands and module paths are adapted to this publication candidate.

Date: 2026-12-23. Project: independent `secure-sitemap-monitor`. Accepted baseline: `private-development-checkpoint` on `main`.

## Result

Phase 05.3 completed against locally generated production HTML reports. The browser suite has 13 test cases and passed in Chromium, Firefox and WebKit. The complete Chromium suite also passed three consecutive times without retries. Desktop, tablet, mobile and narrow viewport checks passed in all three engines. The full regression suite passed 322 tests with 95.35% branch-aware coverage.

Two dashboard defects were found and fixed. The failed status badge had only 1.71:1 contrast on the dark hero background; hero badges now use white text and border. An unbroken diagnostic string expanded the document to 8,169 px at a 320 px viewport; diagnostics now use `overflow-wrap: anywhere`. The tests retain regression cases for both.

## Baseline and isolation

- Baseline commit and branch matched the accepted values above; the working tree was clean before changes, and no Git remote was configured.
- Working directory and resolved project root: `.`. It is a normal directory, not a junction or symbolic link. Python: `.\.venv\Scripts\python.exe`, version 3.11.0.
- Protected original: the protected reference project. Browser binaries: the local Playwright cache. Test reports, screenshots, traces, JUnit XML and generated CLI reports: ignored `reports\browser\` inside the independent project. axe-core download staging and coverage output were under system Temp.
- The 2,294-record protected-original inventory and metadata digest was captured before and after the work. Both are reported below. The original source hashes were checked before and after; no artifacts were created inside the protected original.
- Official browser installation traffic occurred before test execution. Tests navigate only to local `file://` report URLs. Context routing records and aborts any page-originated HTTP(S) request. This does not establish operating-system network isolation.

## Browser automation and dependencies

`tests/browser/conftest.py` provides Playwright page, synthetic report, output, request-blocking, runtime-observation and failure-reporting fixtures. `tests/browser/pages/dashboard_page.py` is a small Page Object using role and report-structure locators. Tests use `create_demo_report`, `build_report`, `render_html`, and `render_json`; they do not construct a parallel HTML dashboard. Summary expectations are independently written from the deterministic synthetic inputs and compared with both HTML and JSON.

The optional `browser` extra is development-only:

| Package | Version | Purpose |
|---|---:|---|
| `playwright` | 1.66.1 | Browser automation API |
| `pytest-playwright` | 0.10.0 | Pytest browser fixtures and failure evidence |
| `pytest-base-url` | 2.1.0 | Pytest base URL fixture integration |

The lock matched all 62 installed third-party distributions. Core runtime dependencies did not change. Playwright and browser binaries are not required to start the CLI or Slack adapter.

Playwright installed and launched these official matching browser builds:

| Engine | Reported browser version | Verification |
|---|---|---|
| Chromium | 161.0.8219.4 | PASS |
| Firefox | 162.0.1 | PASS |
| WebKit | 27.2 | PASS |

Playwright WebKit is not native Safari testing. Viewport emulation is not physical-device testing.

Automated accessibility uses test-only axe-core 4.14.1, Mozilla Public License 2.0. The `axe.min.js` and `LICENSE` files were extracted from the official npm registry package after checking its published SHA-512 SRI:

`sha512-FHfa+lmNjQZfJz1q8wKqIDwC6DExcHt/pkjNQb09a3NPjCKg2rhu5qb2S4r76ASyFNNtuFooJpZe37OgudVGtQ==`

The script is loaded with `page.add_script_tag` only in the tests. It is never included in generated reports. The production HTML remains standalone, script-free, and without external CSS, fonts, images, or JavaScript.

## Browser test inventory and results

There are 13 cases per engine:

- Four content tests: deterministic five-target demo and JSON consistency; mixed healthy/warning/failed and partial results; empty and zero-URL reports; 205 diagnostics with HTML cap and complete JSON.
- Four viewport cases at 1440×900, 768×1024, 390×844 and 320×700. They check no document/body horizontal overflow, target/table/chart/status visibility, footer presence, long name/diagnostic wrapping, table horizontal scroll and access to the final column. Chromium, Firefox and WebKit screenshots are saved for each viewport.
- Two accessibility tests: axe plus document structure, and keyboard-focus inventory. The generated report has no interactive controls requiring keyboard focus.
- Two browser security tests: hostile synthetic text and query redaction; absence of external assets/requests.
- One print-media test. Chromium additionally generated a PDF preview.

| Browser | Content/security/accessibility/print suite | Responsive cases | Result |
|---|---:|---:|---|
| Chromium 161.0.8219.4 | 13/13, three consecutive runs | 4/4 | PASS |
| Firefox 162.0.1 | 13/13 | 4/4 | PASS |
| WebKit 27.2 | 13/13 | 4/4 | PASS |

Final consecutive Chromium durations were 12.33 s, 11.53 s and 12.76 s. Firefox completed the final full matrix in 59.93 s and WebKit in 44.68 s while the two final engine runs were parallel. The final responsive-only reruns took 6.24 s (Chromium), 18.87 s (Firefox) and 10.03 s (WebKit). No automatic retries were enabled. This bounded repeatability result is not a long-term reliability claim.

## Content and responsive checks

The actual offline demo report rendered as `FAILED` with a clear synthetic-demonstration badge. Independently expected counts matched its JSON and dashboard: 5 targets (2 healthy, 2 warning, 1 failed), 4 sitemap documents, 5 URL entries, 3 fresh, 1 stale, 1 missing timestamp, 1 duplicate, and 5 HTTP attempts. Application version, schema 1.0, duration, target rows, statuses, and diagnostics were visible.

The independent mixed report contained 1 healthy, 1 warning and 1 failed partial target; 2 sitemaps, 5 entries, freshness counts 2 fresh, 1 stale, 1 missing and 1 invalid, 1 duplicate, 3 requests, and the expected diagnostic category. Separate zero-target and zero-URL reports showed zero values and no `NaN`/`Infinity`. HTML capped the large synthetic collection to 100 of 205 diagnostics while the JSON retained all 205.

All viewport checks confirmed the page itself stays within the viewport. At narrower widths, the wide table scrolls inside `.table-wrap` and the last column can be brought into view. Long synthetic display names and unbroken diagnostic text wrap without hiding data. The footer remains in the document and readable; it may naturally appear below the initial viewport fold.

## Accessibility

axe-core ran in all three engines using WCAG 2 A/AA, WCAG 2.1 A/AA and best-practice tags: **0 violations, 0 incomplete items** in each engine. Thirty-six axe rules passed in the representative report. Structural assertions covered `lang`, title, one main landmark, one H1, the four H2 sections, column headers, readable status text, and named freshness segments. The page has no interactive controls; focus styling is therefore not applicable.

The first axe run found a serious contrast violation: the failed badge used `#9b3030` text on the hero's `#17364b` background (1.71:1). Hero badges now use white text and a white border; subsequent scans had zero violations. Automated scans do not prove complete WCAG compliance. Manual assistive-technology testing was not performed.

## HTML security, network and runtime observations

Hostile synthetic report values included script and image markup, event-handler attributes, attribute-breaking quotes, a JavaScript-like URL, a sensitive query canary, Unicode and a control character. In each browser, values remained text; there were no injected elements or executable handlers, dialogs, unauthorized navigations, or network attempts. The secret query canary did not appear in HTML or JSON. The report contained no links or external assets.

The browser context records all page-originated HTTP(S) attempts and aborts them before egress. Final test observations contained zero such attempts, zero console errors, zero uncaught page errors and zero failed resources. Browser background/network behavior outside the page context is not asserted.

## Print and failure evidence

Print media was emulated in all three engines. The heading, table, status and diagnostics stayed visible; the print page background, full-width main region and hero print-color adjustment were checked. Chromium generated `reports/browser/print-preview.pdf`. This was print-media emulation, not physical printer testing.

Final Phase 05.6 evidence review found that `reports/browser/evidence/responsive-overflow-before-320.png` and `responsive-after-320.png` are byte-identical (SHA-256 `3c2e5d0b2574bab9a7369a564035a977cdb45d275d0144ab9beca9a20e954dd9`). Do not use this PNG pair as independent before/after proof. The retained `responsive-overflow-before-trace.zip` is separate evidence: its captured HTML contains the unbroken diagnostic and lacks the later `overflow-wrap: anywhere` rule, and its screencast records a 320 × 700 viewport. No distinct archived screenshot was found for the contrast violation; its measured 1.71:1 failure and fix remain documented here and in the regression tests.

The documented runner options `--screenshot only-on-failure --tracing retain-on-failure --output reports/browser/failure-artifacts` enable screenshots and traces on failures. The pytest hook reports test id, browser/version, viewport, console errors, page exceptions, failed resources and HTTP attempts. During defect work, Playwright produced failure screenshots and trace ZIPs. The 320 px overflow screenshot and trace were preserved in `reports/browser/evidence/`; a passing 320 px screenshot is also retained. JUnit XML results are under `reports/browser/results/`. These directories are ignored and contain only synthetic data.

## Defect register

| ID | Requirement | Severity | Reproduction and root cause | Correction and status |
|---|---|---|---|---|
| HTML-04-D1 | HTML-04 | Serious | Open a failed report in axe; the hero's red failed-status text had 1.71:1 contrast against navy. | Hero status badges use white text and border. Regression axe scan is clean in all three engines. RESOLVED. |
| HTML-03-D1 | HTML-03 | Medium | Render an unbroken 960-character diagnostic and open at 320 px; document width reached 8,169 px because the list item had no overflow wrapping. | Added `overflow-wrap: anywhere` to the diagnostic list. 320/390/768/1440 checks pass in all three engines. RESOLVED. |

## Quality gates

- Full regression: **322 passed, 0 failed, 0 skipped** (23.97 s).
- Overall branch-aware coverage: **95.35%**. Per-module coverage: `__init__` 100%, `cli` 94%, `config` 93%, `demo` 93%, `errors` 100%, `execution` 100%, `freshness` 95%, `http_client` 98%, `models` 100%, `monitor` 96%, reporting init 100%, `console` 100%, `files` 91%, `html_report` 100%, `json_report` 90%, reporting models 96%, `sitemap` 94%, Slack init 100%, Slack app 90%, Slack auth 100%, Slack commands 100%, Slack config 93%, Slack delivery 95%, Slack jobs 99%, Slack rate limit 97%, Slack replay 95%, Slack responses 98%, `url_policy` 95%.
- Existing Phase 05.1 integration suite: 35/35 passed. Phase 05.2 E2E suite: 22/22 passed.
- Ruff lint and formatting passed; 76 Python files formatted. Strict mypy passed for 28 source files.
- `pip check` passed. PyPI and OSV `pip-audit` runs reported no known vulnerabilities; the unpublished editable project was the only skipped distribution. Browser binary and JavaScript asset vulnerability status is not covered by Python `pip-audit`.
- Editable install passed. The offline demo CLI generated HTML and JSON; its exit code 1 is expected because the synthetic demo intentionally includes a failed target. Source distribution and wheel builds succeeded in system Temp.
- No CI browser execution is claimed; that work remains Phase 06.

## Requirement traceability

| Requirement | Test | Engine/viewport | Actual result | Evidence |
|---|---|---|---|---|
| HTML-01 | `test_report_remains_usable_and_page_does_not_overflow` | All engines, 1440×900 | PASS | `reports/browser/screenshots/{chromium,firefox,webkit}-desktop.png` |
| HTML-02 | Same responsive test | All engines, 768×1024 | PASS; table remains scrollable | `reports/browser/screenshots/*-tablet.png` |
| HTML-03 | Same responsive test | All engines, 390×844 and 320×700 | PASS; no page overflow | `reports/browser/screenshots/*-{mobile,narrow}.png` |
| HTML-04 | Axe and semantic-structure test; keyboard inventory test | All engines | PASS; 0 violations, 0 incomplete | JUnit and console test output under `reports/browser/results/` |
| HTML-05 | `observations` fixture and suite assertions | All engines | PASS; 0 console/page/resource errors | JUnit matrix results |
| HTML-06 | `observations` request route; offline-assets test | All engines | PASS; 0 HTTP(S) attempts | JUnit matrix results |
| HTML-07 | Malicious-text and redaction test | All engines | PASS; 0 injected elements, dialogs, external requests or unauthorized navigation | Test output and browser trace on failure |
| HTML-08 | Print-media test | All engines; PDF Chromium | PASS | `reports/browser/print-preview.pdf` |

The same production HTML and reporting pipeline is exercised in the full 322-test regression suite. No public host, live sitemap, Slack endpoint, external website or public listener was used.

## Remaining boundaries and proposed Phase 05.4

NET-08 DNS cancellation and long-running resolver availability remain **PARTIAL**, with the saturation/recovery investigation assigned to Phase 05.5. Physical phones/tablets, native Safari, production traffic, manual screen-reader testing, long-duration stress, and CI browser execution were not performed. No browser baseline snapshots are committed.

Proposed Phase 05.4 scope: local-only Slack callback integration over a synthetic HTTPS endpoint, including callback TLS hostname verification, destination pinning, no redirects, response-size/time limits and shutdown behavior. Use fabricated signatures and synthetic data; do not contact Slack or use credentials. This phase was not started and requires its own review/authorization.

## Completion checkpoint

- Playwright installed: YES. Browser automation: YES. Page Object Model: YES. Production-generated HTML tested: YES.
- Chromium, Firefox, WebKit: PASS. Desktop, tablet and mobile viewport checks: PASS. 320 px narrow check: PASS. Native mobile device/Safari: NOT RUN.
- axe: PASS, zero violations and incomplete items. HTML injection: PASS. External page requests: 0. Unexpected console/page/runtime errors: 0. Print emulation: PASS.
- Overall coverage 95.35%; HTTP client 98%; all production modules at least 90%. NET-08 remains PARTIAL.
- Browser Python packages are pinned and the 62-distribution lock matches. PyPI/OSV: no known Python package vulnerabilities; editable project excluded. Browser binaries and axe-core have separate audit boundaries.
- Gitleaks v8.30.0 staged scan of the implementation commit: no findings. The final staged documentation, full history and tracked snapshot are scanned after the documentation checkpoint.
- Protected-original inventory: 2,294 records, unchanged; SHA-256 `00712b9750dc4bb78de09542d56cd7dd143834331bc739d9c38c343e75f29452`. Original `app.py` remains `79EFF4C85C37D5585B088B8BB9A5872D5DB0A4826BEE6EDE629D87FB94AAFAD8`; `protected reference script` remains `4A47E2E462FAC8F0137E5E56DB610A672875C7FBB90D715FB9993C72805083CC`. No artifacts were created inside the original project.
- The independent checkout remains on `main` with no configured remote. Final commit hash and clean-tree status are reported after the local documentation checkpoint.
