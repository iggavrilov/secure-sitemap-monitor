# QA strategy

## Test levels

- Unit: TOML decoding, schema validation, URL syntax, bounds, and CLI exit behavior.
- Integration: controlled local real-socket HTTPS for the HTTP transport; injected DNS and test-only policy boundaries are explicitly identified.
- End-to-end: the in-process CLI, production configuration loader, execution wrapper, monitor, secure transport, XML parser, report model and output adapters run against controlled loopback HTTPS responses.
- API: later optional web adapter using Flask's test client and fabricated Slack signatures.
- Security: signature/replay, callback policy, SSRF, response limits, XML attacks, and log redaction.
- Regression: deterministic synthetic XML and configuration fixtures for each supported case.

Positive, negative, and exact-boundary cases are required. Automated network tests may use only controlled loopback infrastructure with an external-network guard; they must not contact live monitoring targets. Synthetic XML fixtures cover namespaced URL sets, indexes, malformed input, absent/invalid dates, cycles, and limits.

## Current gates

Phase 06.4 adds manually selected, bounded performance and soak profiles. The gate checks exact test selection, JUnit outcomes and measurement evidence. See the [performance workflow record](ci/phase06-04-performance-workflows.md).

Phase 06.3 adds independent security evidence gates and tests for malformed, missing and failed scanner reports. The security workflow does not replace regression or coverage checks. See the [Phase 06.3 record](ci/phase06-03-security-automation.md).

The Phase 05.6 sign-off floor is 90% branch-aware coverage overall and at least 90% for every production module, enforced by `coverage.report.fail_under = 90` plus a per-module check of coverage JSON. Run pytest/coverage, Ruff lint and formatting, mypy, package builds, Gitleaks intended/staged/history/tracked scans, and pip-audit using PyPI and OSV. Do not weaken thresholds or claim a scan passed if unavailable. Coverage complements targeted negative and boundary cases; it does not replace them.

Phase 04.3 adds offline CLI orchestration tests, deterministic demo tests, JSON schema/ordering checks, console summary checks, HTML escaping/script-free checks, and report file overwrite-policy tests. The target for new CLI and reporting modules is at least 90% line coverage. Run-level checks use a stub monitor; demo checks use an in-memory transport. No tests contact live hosts.

Phase 05.3 uses the optional `browser` development extra (Playwright, pytest-playwright and pytest-base-url) and official Playwright Chromium, Firefox and WebKit builds. Tests open production-rendered local HTML reports through `file://`; all page-originated HTTP(S) requests are recorded and aborted. axe-core is injected from a checksum-verified local test asset and is absent from production reports. Responsive emulation covers 1440×900, 768×1024, 390×844 and 320×700; it is not native mobile-device testing. See the [Phase 05.3 report](qa/phase05-03-playwright-dashboard.md).

## HTTP and URL security regression cases

Phase 04.1 tests use synthetic resolver answers and fake urllib3 responses. They cover URL scheme/credential/port/hostname policy, all-answer DNS rejection, IPv4-mapped IPv6, redirect validation and loops, response sizes, content encoding, timeout/error classification, retry bounds, and literal-IP dialing while retaining the hostname for TLS. No test resolves or contacts a public service.

Phase 04.2 tests use synthetic XML fixtures and stub transports. They cover URL sets/indexes, malformed and prohibited XML, supported date/time forms, timestamp boundaries, nested/repeated/cyclic indexes, same-origin policy, budgets, and bounded concurrency. The transport stub invokes the shared guard for each simulated attempt. No live website is contacted.

Phase 04.4 tests fabricate Slack signatures and form payloads. They cover timestamp and signature rejection, allowlists, exact command parsing, replay and rate bounds, queue behavior, callback-host/DNS/TLS policy, response limits, and redacted safe outcomes. Monitoring and response delivery are injected stubs. The suite does not contact Slack or live monitoring targets. Flask remains an optional dependency and CLI startup is checked independently.

Phase 05.1 implemented a loopback-only HTTPS server, synthetic CA fixtures, SNI and certificate checks, pinned-peer checks, response/redirect/error cases, timeout/deadline cases, and an external-network guard. Three final consecutive integration runs each passed 35 tests. The full 269-test regression suite passed at 93.53% coverage; the HTTP client module measured 85%. NET-08 remains PARTIAL because blocking OS resolver calls cannot be cancelled even though the number of daemon workers and caller wait are bounded. See the [Phase 05.1 integration report](qa/phase05-01-http-tls-integration.md).

Phase 05.2 E2E tests use that same loopback HTTPS fixture with route-selected synthetic sitemap XML. The CLI is run in-process through actual config loading, target selection, `run_targets`, production monitor, transport, parser, aggregation and report rendering. Only resolver answers, the exact test host/port policy, and synthetic CA trust are injected. A subprocess smoke test covers CLI version/help without network. The real monitoring command is not run as a subprocess because that would require carrying test-only private-network allowances across a process boundary. See the [Phase 05.2 report](qa/phase05-02-end-to-end-monitoring.md).

The Phase 05.2 coverage remediation raised `http_client.py` above 90% using behavioral tests for DNS-worker start/timeout/recovery, connection deadline cleanup, `MaxRetryError` reason mapping and response/pool closure. NET-08 remains partial; Phase 05.5 is assigned resolver saturation, repeated-timeout recovery, shutdown and availability implications.

Phase 05.5 adds opt-in parser, monitoring, report, Slack queue, DNS saturation and reliability profiles. The default suite deselects these long profiles; three identical performance/stress runs passed, followed by one five-minute local soak with 600 accepted requests and callbacks. The 50,000-entry parser input stayed below the pre-registered 256 MiB traced-memory cap. Queue, worker, request-budget, and synthetic resolver recovery bounds held. Windows RSS and handle readings were unavailable in the test runtime, so no process-level leak conclusion is made. NET-08 remains partial because an in-flight OS resolver call cannot be cancelled. Full results and scope limits are in the [Phase 05.5 report](qa/phase05-05-performance-reliability.md).

Phase 05.6 completed the documented local regression and browser matrix: 353 default tests, 13 cases in each of Chromium/Firefox/WebKit, 18 opt-in performance/stress cases, and one final five-minute soak. Branch-aware coverage is 95.62% (96.63% statements; 91.85% branches); every production module is at least 90%. The coverage floor is now 90%, and per-module enforcement is documented for Phase 06. The final [traceability matrix](qa/requirements-traceability-matrix.md) has 35 PASS, 4 PARTIAL, and 1 NOT RUN requirement; NET-08 remains PARTIAL. Parallel test isolation, cross-platform behavior, process RSS/handles, and manual assistive-technology verification remain open limitations. See the [final Phase 05.6 report](qa/phase05-06-final-qa-report.md).

Phase 06.1 adds a Windows/Python 3.11 GitHub Actions foundation with exact-lock installation, Ruff, strict mypy, 90% total and per-production-module branch-aware coverage, non-browser regression, package builds, CLI smoke checks, and test/coverage artifacts. Its selected suite excludes browser (13 cases) and opt-in performance/stress/soak (19 cases); it retains unit, integration, controlled HTTP/TLS, local Slack, and monitoring E2E tests. GitHub-hosted execution is not inferred from local validation. NET-08 and every other Phase 05 partial/unrun requirement remain unchanged. See [the Phase 06.1 CI report](ci/phase06-01-ci-foundation.md) and [CI/CD architecture](ci/architecture.md).

Remaining Phase 05 work is listed in [phase05-qa-requirements.md](phase05-qa-requirements.md). Phase 05.1 does not establish live-target or production behavior and does not start Phase 05.2.

Phase 05.3 added 13 browser test cases per engine, run on Chromium, Firefox and WebKit, and repeated the complete Chromium suite three times without retries. The full 322-test regression suite passed with 95.35% coverage; all source modules remained at or above 90%. Browser binaries are outside the checkout, while generated reports, screenshots, traces and JUnit files are under ignored `reports/browser/`. GitHub Actions browser execution remains planned for Phase 06.

Phase 05.4 adds actual signed HTTP through a loopback WSGI server, barrier-synchronized replay and per-scope rate checks, real bounded workers, and actual HTTPS callback POSTs to a synthetic TLS receiver. The integrated path invokes production `run_targets` and monitoring code with only local DNS, trust and destination policy injected. The exact repeatability runs, latency evidence, test limitations and requirement links are recorded in [the Phase 05.4 report](qa/phase05-04-slack-integration.md). These tests make no claim about real Slack or production SLA behavior.

Phase 06.2 configures independent Windows 2025 and Ubuntu 24.04 Python 3.11 quality jobs plus all six Windows/Ubuntu × Chromium/Firefox/WebKit browser combinations. Each quality job enforces the existing overall and per-module 90% branch-aware coverage thresholds. Browser jobs run the 13 existing production-generated dashboard cases and retain unique JUnit, screenshot and failure-trace artifacts. Local Windows regression and all three browser engines passed. Linux and GitHub-hosted execution remain NOT RUN, so Linux support is not verified. See [the Phase 06.2 CI record](ci/phase06-02-cross-platform-browser-ci.md).
