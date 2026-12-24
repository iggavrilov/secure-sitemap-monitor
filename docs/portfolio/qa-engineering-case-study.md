# QA Engineering Case Study — Secure Sitemap Monitoring

## Executive summary

A sitemap can be reachable while its content is stale, incomplete or unsafe to retrieve. This independent portfolio implementation checks configured HTTPS sitemaps, traverses indexes within limits, classifies page timestamps and produces console, JSON and standalone HTML reports. An optional Slack adapter accepts authenticated commands. The project is unaffiliated with UFC and has no production deployment or commercial adoption claim.

The QA approach follows failure boundaries from URL validation through reporting. Deterministic fixtures cover edge cases, controlled sockets exercise transport behavior, and browser tests verify the generated dashboard. The [visual overview](visual-overview.md) shows the architecture and evidence.

| Local evidence | Result |
| --- | --- |
| Unique collected cases | 431 |
| Default regression | 412 passed, including 13 browser cases |
| Non-browser regression | 399 passed |
| Browser matrix | 13 cases per engine on Windows, 39 executions across Chromium, Firefox and WebKit |
| Opt-in workloads | 18 performance/stress cases and one five-minute soak passed in Phase 06.4 |
| Branch-aware coverage | 95.62% combined, all 28 production modules at least 90% |

The 39 browser executions repeat 13 unique cases. The default suite excludes the 19 opt-in cases. The 26 quality, 21 security and 12 performance gate tests are included in the non-browser total. See the [final CI report](../ci/phase06-final-ci-report.md) and [Phase 07.3 review](phase07-03-case-study-review.md) for evidence scope.

## Context and architecture

The CLI validates TOML configuration and selects targets. Shared execution supplies a deadline and request budget to the monitor. The HTTP client validates destinations and verifies TLS. The parser accepts bounded sitemap XML, and freshness classification feeds typed target results. Report builders produce a common model for three renderers. The optional Flask adapter submits work to a bounded runner and validates callback destinations. The [architecture diagrams](visual-overview.md#application-architecture) and [report schema](../report-schema.md) provide the detailed boundaries.

## Risk assessment and test strategy

Priorities follow the existing requirements and consequences of failure. The matrix records priorities and acceptance criteria. No new numerical risk score is assigned here.

| Risk | Requirement and acceptance | Verification approach |
| --- | --- | --- |
| False freshness or incomplete traversal | MON-01, MON-03, MON-04 and MON-05 require correct traversal, partial outcomes and shared budgets | [Monitoring E2E](../../tests/e2e/test_cli_monitoring.py) checks nested indexes, timestamp boundaries, cycles and failures |
| SSRF, DNS rebinding or wrong TLS identity | NET-02 through NET-05 require SNI, certificate rejection and pinned peers | [TLS integration](../../tests/integration/test_tls_integration.py) observes actual sockets and rejects mixed DNS answers |
| Slow or oversized responses | NET-07 requires a bounded operation deadline | [HTTP integration](../../tests/integration/test_http_integration.py) checks slow streams, retries, redirects and cleanup |
| Malicious XML or excessive work | Traversal and parser limits must stop unsafe or oversized input | [Parser tests](../../tests/unit/test_sitemap.py) and [E2E tests](../../tests/e2e/test_cli_monitoring.py) exercise malformed documents and limits |
| Unauthorized commands or replay | Signed requests, allowlists, replay and rate controls must reject unsafe work | [Slack concurrency tests](../../tests/integration/test_slack_concurrency.py) and [callback tests](../../tests/integration/test_slack_callback_tls.py) |
| Injection, layout or accessibility regression | HTML-03 and HTML-04 cover responsive behavior and accessibility basics | [Browser tests](../../tests/browser) inspect the generated HTML, run axe and intercept external requests |
| Dependency exposure or flaky automation | QA-05 and QA-06 support repeatability and traceability | [Quality gates](../../tests/unit/test_quality_gate.py), [security gates](../../tests/unit/test_security_gate.py) and [performance gates](../../tests/unit/test_performance_gate.py) validate evidence and failure handling |

The [requirements matrix](../qa/requirements-traceability-matrix.md) connects each identifier to acceptance criteria, test names, method, expected and actual results, status, defects and limitations. NET-05 is PASS for the controlled pinning scope. NET-08 remains PARTIAL. QA-03 is NOT RUN, and QA-04 and QA-07 remain PARTIAL. The historical matrix has 35 PASS, four PARTIAL and one NOT RUN across 40 requirements.

## Test automation architecture

Unit tests isolate parsing, policies, formatting and gate decisions. Integration fixtures generate a local CA and start ephemeral loopback servers. Test-only resolver and destination-policy injection allows real socket handshakes while preserving production TLS verification. The socket ledger and server request lists independently observe connections. E2E tests exercise the production CLI orchestration, transport, parser and renderers against those servers. Slack tests cover signed HTTP, queue lifecycle and real local TLS callbacks in separate scenarios.

Playwright opens locally generated reports through a shared page object and fixtures. Browser contexts abort HTTP(S) requests and collect runtime errors. Integration and performance guards reject non-loopback connections. Fixtures release servers, workers, sockets and temporary certificate files. Default selection excludes performance, stress and soak. Those profiles run explicitly. JUnit, coverage, screenshots and failure traces support diagnosis. The [QA strategy](../qa-strategy.md), [test execution summary](../qa/test-execution-summary.md) and [test architecture diagram](visual-overview.md#test-architecture) describe the layers.

## HTTP and TLS verification

A trusted local handshake checks the server-observed SNI hostname and the actual peer address. Tests cover IPv4 and IPv6 where available, and reject untrusted, expired and hostname-mismatched certificates without retry. A changed resolver answer after validation does not change the pinned socket destination. Redirect tests revalidate each hop and exercise loops, limits and shared budgets. Response tests cover byte boundaries, encoding, delayed headers, slow streams and resource closure.

Mocked tests make policy branches deterministic. Real sockets additionally exercise TLS negotiation, hostname verification and cleanup. The local policy is restricted to test fixtures. No live monitoring target or external TLS service was verified. See the [HTTP/TLS report](../qa/phase05-01-http-tls-integration.md) and [end-to-end report](../qa/phase05-02-end-to-end-monitoring.md).

## Browser and accessibility verification

Chromium, Firefox and WebKit cover 1440 × 900, 768 × 1024, 390 × 844 and 320 × 700 viewports. Tests check document overflow, internal table scrolling, content, status visibility and print media. Axe-core and semantic assertions check automated accessibility basics. Hostile synthetic strings remain inert, sensitive URL values are redacted, and request interception detects external page requests.

The [desktop and mobile captures](visual-overview.md#dashboard) show production-rendered synthetic data. Viewport emulation does not establish physical-device behavior. Playwright WebKit does not establish native Safari behavior, and automated checks do not establish full WCAG compliance. See the [browser report](../qa/phase05-03-playwright-dashboard.md).

## Responsive defect HTML-03-D1

The recorded medium-severity defect appeared when a 960-character unbroken diagnostic was rendered at 320 px. The expected page width stayed within the viewport. The measured document width reached 8,169 px. Diagnostic list text lacked overflow wrapping. Adding `overflow-wrap: anywhere` to the diagnostic list corrected the layout.

The [isolated replay](visual-overview.md#html-03-d1-responsive-overflow) uses the retained synthetic pre-fix HTML and a separate copy with the documented rule. It measured 8,169 px before and 320 px after. The historical PNG pair was byte-identical and cannot establish a before/after comparison. The [responsive regression test](../../tests/browser/test_dashboard_responsive.py) checks page width and table access across the four viewports. Status is RESOLVED within the tested scope.

## Accessibility defect HTML-04-D1

The recorded serious defect was a failed badge with 1.71:1 contrast against the dark hero. Axe detected the contrast violation. The badge inherited a red foreground that lacked sufficient contrast on the dark background. Hero badges were changed to white text and border.

The [accessibility tests](../../tests/browser/test_dashboard_accessibility.py) exercise axe and document structure in all three engines. The historical browser report records zero violations and zero incomplete items after the fix. No distinct original failure screenshot was retained. Manual assistive-technology assessment remains open.

## Security verification

The threat model covers unsafe destinations, DNS rebinding, invalid TLS identity, malicious XML, unauthorized commands, replay, resource exhaustion and unsafe output. HTTPS URL policy rejects prohibited destinations. Every DNS answer is checked and the connection uses a validated literal address with TLS hostname verification. Redirects are revalidated. Defused XML parsing and traversal bounds limit hostile documents.

Slack verifies the raw-body signature and timestamp before authorization, replay and rate checks. A bounded queue limits accepted work. Callback delivery validates the host and destination and retains TLS verification. Reports redact sensitive URL values and escape HTML. Tests cover rejection paths and bounded behavior as well as successful requests. See [security design](../security.md) and the [Slack verification report](../qa/phase05-04-slack-integration.md). No independent penetration test or security certification is claimed.

### Concurrent replay control

The [barrier-synchronized integration test](../../tests/integration/test_slack_concurrency.py) releases 16 identical signed HTTP requests together against a local WSGI endpoint. The test counts one acceptance and 15 replay responses, waits for the real bounded job queue to drain, and observes one delivery through an injected delivery double. The historical report records one monitor execution and one callback. Separate [callback TLS tests](../../tests/integration/test_slack_callback_tls.py) exercise real local HTTPS delivery.

Concurrent requests can race a check and reservation if replay state is not atomic. This is a verified control example. The defect register does not identify it as a discovered production defect. Replay and rate state are process-local, so multiple WSGI processes do not share protection.

## DNS resilience and NET-08

The original synchronous resolver could outlive caller timeout accounting. The monitor now uses four fixed daemon resolver slots with bounded caller waits. When all slots are occupied, further lookups fail closed. Synthetic saturation tests occupied four slots and rejected 100 additional calls without creating more workers. After the controlled calls returned, slots recovered and a later local monitor and callback succeeded.

A blocked OS `getaddrinfo` call cannot be forcibly cancelled by Python. Slots can remain occupied indefinitely. Monitoring may fail while saturated, and callback resolution uses a separate deadline-bound path that can also fail during a DNS outage. A supervised restart can reclaim process-local state at the cost of interrupting work.

The [risk register](../qa/residual-risk-register.md) records subprocess isolation and a custom asynchronous resolver as evaluated alternatives. They add lifecycle or resolver-semantics and trust considerations. The bounded design was retained for the tested scope. NET-08 remains PARTIAL. The owner has accepted the residual risk for demonstration and portfolio use only. Production deployment is not authorized.

## Performance and reliability

The Phase 06.4 [final CI report](../ci/phase06-final-ci-report.md) records 18 performance/stress cases passed in 47.87 seconds. Workloads exercised synthetic XML sizes, local TLS monitoring concurrency, report rendering, Slack queue pressure and DNS saturation. Limits remained in force. The retained JUnit suite records 47.698 seconds and the gate wrapper records 48.844 seconds, which use different timing boundaries from the reported profile duration.

The five-minute soak paced signed local requests and completed 600 requests, 600 jobs and 600 local HTTPS callbacks. ACK p95 was 38.00 ms, queue depth after drain was zero, and 12 injected monitoring faults produced safe responses. The workload rate is a test design choice. These observations do not establish maximum throughput, production capacity or an SLA. Process RSS and OS handle readings were unavailable, so leak freedom cannot be established.

## Flaky-test investigation

| Finding | Reproduction and cause | Correction and verification |
| --- | --- | --- |
| PERF-06.4-D1, medium | Five cases used a fixed date. Once it aged beyond the freshness threshold, expected fresh entries became stale | Monitoring and DNS fixtures generate current UTC timestamps. The corrected profile passed |
| PERF-06.4-D2, medium | A duplicate burst crossed a second boundary. Signing each request separately created distinct fingerprints and allowed two acceptances | The burst reuses one signed header set. The corrected profile passed the single-acceptance assertion |

These were test-fixture defects. Production behavior and acceptance limits were unchanged. The [defect register](../qa/defect-register.md) preserves the recorded causes and statuses.

## CI/CD and DevSecOps

The configured CI workflow covers Windows and Ubuntu regression and six OS/browser combinations. It verifies the exact dependency lock, runs Ruff and strict mypy, enforces 90% overall and per-module branch-aware coverage, builds distributions and runs offline smoke checks. JUnit, coverage and build evidence are collected as artifacts.

The security workflow uses Gitleaks, PyPI and OSV audits, Bandit and a validated CycloneDX SBOM. The local checkpoint audited 86 locked Python packages with zero known vulnerabilities, found zero gated Bandit issues and ten reviewed low-severity findings, and produced 87 SBOM components. Python audits exclude browser binaries and test-only JavaScript. The manual performance workflow provides bounded stress and soak profiles. Dependabot is configured for weekly updates, with manual lock maintenance.

Actions are pinned to immutable revisions, contents permission is read-only and jobs have timeouts. Failed gates propagate failure. Local workflow syntax validation used actionlint. GitHub-hosted, Linux and Dependabot execution remain NOT RUN. See [CI architecture](../ci/architecture.md) and the [final CI report](../ci/phase06-final-ci-report.md).

## Engineering decisions and lessons

- Controlled real sockets add transport evidence while keeping tests independent of live services. Their scope is limited to the injected local policy.
- Per-module gates expose weak areas that an aggregate percentage can conceal. Coverage still needs meaningful negative and boundary assertions.
- Bounded concurrency and fail-closed policies reduce uncontrolled work. Saturation can still reduce availability.
- Opt-in extended profiles keep ordinary regression practical. Their local timing results depend on the workload and host.
- Exact dependency locking improves repeatability. Advisory results are dated snapshots and lock updates require review.
- The replay fixture failure illustrates why deterministic identity matters. The timestamp failure illustrates why freshness fixtures must control their clock or generate current data.

## Residual risks and reproduction

The [residual-risk register](../qa/residual-risk-register.md) retains DNS availability, process measurement, isolation/platform and visual-evidence limitations. Manual accessibility, physical devices and hosted execution remain unverified. The owner has declared publication rights and accepted NET-08 for demonstration and portfolio use only. Other residual risks remain open. Historical development evidence was reviewed before preparing this snapshot.

From the repository root, the [README](../../README.md) provides environment setup and offline demo commands. Run the non-browser selection with branch coverage and then enforce the module gate using the commands in the [asset manifest](asset-manifest.md). Run the opt-in profiles only when the local environment is ready. The [interview guide](interview-guide.md) provides discussion prompts and evidence-based portfolio wording.
