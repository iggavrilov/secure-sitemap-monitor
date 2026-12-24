# Changelog

## 1.0.0

- First stable portfolio release of the Python sitemap monitor and CLI.
- Includes bounded HTTPS traversal, freshness analysis, console/JSON/HTML reports and an offline demo.
- Includes an optional signed Slack adapter with replay, rate, queue and callback controls.
- Verifies Windows and Ubuntu regression, six Playwright matrix cells, security gates, performance and a five-minute soak.
- Stabilizes the loopback Slack concurrency fixture and adds a 50-run Linux stability workflow.
- NET-08 remains partial because in-flight operating-system DNS calls cannot be forcibly cancelled.

## 0.1.0.dev0

- Added the manual performance and soak workflow, evidence gates and final CI report. Corrected time-dependent performance fixtures.

- Added Phase 06.3 security workflow, dependency audits, Bandit, CycloneDX evidence and Dependabot configuration. Hardened JUnit XML parsing in CI tools. See `docs/ci/phase06-03-security-automation.md`.

- Initialized independent project foundation, typed TOML validation, and offline CLI configuration validation.
- Added runtime URL policy and bounded pinned-address HTTPS GET transport.
- Added hardened sitemap parsing, bounded index traversal, timestamp freshness rules, and structured target results.
- Added sequential CLI monitoring with shared run budgets, console/JSON/standalone HTML reports, safe file output, and an offline deterministic demonstration.
- Added an optional Flask Slack slash-command adapter with signed-request verification, workspace/user allowlists, replay and rate controls, bounded background jobs, and pinned HTTPS response delivery.
- Added Slack integration and deployment documentation; no Slack app or workspace was configured.
- Completed the Phase 04.5 dependency audit checkpoint: PyPI and OSV each reported no known vulnerabilities among 52 installed third-party packages; added the Phase 05 integration QA inventory and core implementation review.
- Added Phase 05.1 loopback-only real-socket HTTP/TLS integration tests with synthetic CA trust, IPv4/IPv6, SNI, certificate rejection, destination pinning, response limits, redirects, deadlines, cleanup and external-network blocking. Added four fixed daemon DNS resolver slots and tightened streaming deadline handling; DNS cancellation remains limited by blocking OS calls. See `docs/qa/phase05-01-http-tls-integration.md`.
- Added Phase 05.2 in-process CLI end-to-end monitoring tests over controlled local HTTPS, including nested traversal, freshness/duplicates, partial failures, request budgets, concurrency, deadline handling and report consistency. Corrected monitoring classification for deadline and response-size failures; added behavioral HTTP transport coverage tests. See `docs/qa/phase05-02-end-to-end-monitoring.md`.
- Added optional Playwright browser automation for production-generated dashboard HTML across Chromium, Firefox and WebKit, with desktop/tablet/mobile/narrow viewport checks, local axe-core accessibility scans, request blocking, injection regressions and print verification. Fixed hero status contrast and wrapping of long diagnostics. See `docs/qa/phase05-03-playwright-dashboard.md`.
- Added Phase 05.4 local Slack integration verification: actual signed HTTP through loopback WSGI, concurrent replay/rate and queue tests, fixed-worker lifecycle checks, and real pinned HTTPS callback delivery with synthetic TLS. The accepted Slack request is exercised through the production monitoring/report pipeline. No real Slack workspace, Slack endpoint or live monitor target was contacted. See `docs/qa/phase05-04-slack-integration.md`.
- Added Phase 05.5 opt-in local performance, stress, resolver saturation/recovery, report scalability, and bounded Slack soak verification. Three identical 18-test performance/stress profiles passed; the five-minute soak completed 600 signed requests and 600 local TLS callbacks. DNS architecture is unchanged and NET-08 remains partial because Python cannot cancel a blocked OS resolver call. See `docs/qa/phase05-05-performance-reliability.md`.
- Completed Phase 05.6 final QA consolidation: 353 default tests passed at 95.62% branch-aware coverage, all 28 production modules exceeded 90%, 13 browser cases passed in each of Chromium/Firefox/WebKit, the final 18-case performance/stress profile and five-minute 600-callback soak passed, and the configured total coverage floor was raised to 90%. NET-08 remains partial; process RSS/handle profiling and cross-platform/parallel-isolation verification remain limited. See `docs/qa/phase05-06-final-qa-report.md`.
- Added the Phase 06.1 Windows/Python 3.11 GitHub Actions foundation with immutable action pins, exact development-lock verification, lint/format/type checks, non-browser regression, total and per-module branch-aware coverage gates, build and CLI smoke checks, and result-derived CI artifacts. Hosted CI has not run; NET-08 and all Phase 05 residual risks remain open. See `docs/ci/phase06-01-ci-foundation.md`.
- Extended CI in Phase 06.2 with explicit Windows 2025 and Ubuntu 24.04 Python 3.11 quality jobs and all six Windows/Ubuntu × Chromium/Firefox/WebKit browser jobs. Local Windows Chromium, Firefox and WebKit each passed the 13-case suite. Linux and GitHub-hosted jobs remain unrun; NET-08 and residual risks remain open. See `docs/ci/phase06-02-cross-platform-browser-ci.md`.
