# QA engineering interview guide

Use these prompts to discuss the project evidence. Adapt any personal contribution statements to the work you can substantiate. The [case study](qa-engineering-case-study.md) links to the underlying tests and reports.

## Discussion questions

### 1. Why build a sitemap monitor?

A reachable sitemap can still contain stale, missing or unsafe data. This independent portfolio implementation combines bounded retrieval, freshness analysis and structured reporting. It has no official UFC affiliation or production deployment. See the [README](../../README.md).

### 2. How did the risks shape the test strategy?

The matrix prioritizes transport identity, destination safety, partial results and shared budgets. Unit tests cover policy boundaries, local socket tests cover transport and E2E tests check the assembled pipeline. The [traceability matrix](../qa/requirements-traceability-matrix.md) records the acceptance criteria and status.

### 3. How should the test counts be interpreted?

The inventory contains 431 unique cases. The default selection contains 412, including 13 browser cases. The non-browser selection contains 399. Running those same 13 cases in three engines produces 39 browser executions. The 18 performance/stress cases and one soak are opt-in. See the [execution summary](../qa/test-execution-summary.md) and [final CI report](../ci/phase06-final-ci-report.md).

### 4. Why enforce per-module coverage?

An aggregate can hide a weak module. The gate checks branch-aware coverage overall and for each production module at a 90% floor. The local result was 95.62% overall, with all 28 modules meeting the floor. Meaningful assertions and failure paths still matter. See [quality-gate tests](../../tests/unit/test_quality_gate.py).

### 5. What does a real TLS test add?

A synthetic CA and loopback server allow actual handshakes. The server records SNI and the socket ledger records the peer. Tests reject expired, untrusted and wrong-host certificates, while verification remains enabled. The test-only destination policy is narrowly injected. See [TLS integration](../../tests/integration/test_tls_integration.py).

### 6. How was SSRF protection verified?

Tests exercise URL syntax and all-answer address classification. A changed DNS answer after validation cannot redirect the pinned socket. Mixed permitted and prohibited answers fail before connection. Local policy injection enables loopback tests without changing production defaults. See [URL policy tests](../../tests/unit/test_url_policy.py) and [TLS integration](../../tests/integration/test_tls_integration.py).

### 7. How are browser tests organized?

A page object and shared fixtures open production-generated local HTML. Chromium, Firefox and WebKit cover four viewports, content, responsive layout, security, accessibility and print media. HTTP(S) requests are intercepted and aborted. WebKit emulation does not establish native Safari behavior. See the [visual overview](visual-overview.md).

### 8. How was the contrast defect detected?

Axe flagged the failed badge against the dark hero. The recorded ratio was 1.71:1. White text and border corrected the hero badge, and subsequent automated checks passed in all three engines. Manual assistive-technology testing remains open. See the [browser report](../qa/phase05-03-playwright-dashboard.md).

### 9. How does the replay test avoid a timing guess?

Sixteen requests wait at a barrier and use identical signed data. The test counts one acceptance and fifteen replay responses, drains the real job queue and counts one injected delivery. Separate tests exercise actual local TLS callback delivery. Replay state is process-local. See [concurrent replay](../../tests/integration/test_slack_concurrency.py).

### 10. What caused the flaky performance fixtures?

PERF-06.4-D1 used a date that aged beyond the freshness threshold. Monitoring and DNS fixtures now generate current UTC timestamps. PERF-06.4-D2 signed duplicates across second boundaries. The burst now shares one signed header set. The corrected profile passed. See the [defect register](../qa/defect-register.md).

### 11. What did the soak establish?

A five-minute paced synthetic workload completed 600 signed requests, jobs and local HTTPS callbacks. ACK p95 was 38.00 ms and the queue drained to zero. Twelve injected faults produced safe responses. RSS and handle measurements were unavailable. The result does not establish production capacity or leak freedom. See the [final CI report](../ci/phase06-final-ci-report.md).

### 12. How do the security gates work?

The configured workflow scans history and the tracked snapshot with Gitleaks, audits locked Python packages against PyPI and OSV, runs Bandit and validates a CycloneDX inventory. The local checkpoint found zero known Python vulnerabilities, zero gated Bandit findings and ten reviewed low findings. Browser binaries and test-only JavaScript are outside those Python audits. See [security automation](../ci/phase06-03-security-automation.md).

### 13. What does NET-08 mean?

Caller waiting and resolver worker count are bounded. Four synthetic stalled calls filled the slots. 100 further calls failed closed. Recovery occurred after the synthetic calls returned. Python cannot cancel an in-flight OS resolver call, so NET-08 remains PARTIAL. See the [risk register](../qa/residual-risk-register.md).

### 14. What remains unverified?

Linux, GitHub-hosted workflows and Dependabot have not run. Parallel test isolation, native Safari, physical devices and manual accessibility assessment remain open. Publication rights and owner acceptance of residual risks require decisions. The publication handover identifies six historical confidentiality blockers.

### 15. What would you improve next?

After authorization, verify the configured hosted matrix and investigate platform-specific failures. Collect process RSS and handle measurements in a supported environment. Evaluate stronger resolver isolation only with a separate design review. Preserve the existing fail-closed behavior and record the trade-offs.

## Portfolio and CV wording

### Repository description

Secure sitemap monitoring with risk-based QA, local TLS and Playwright testing, and automated quality gates.

### Portfolio description

An independent Python sitemap monitoring project with bounded HTTPS retrieval, freshness analysis and structured reports. Its QA evidence spans controlled TLS integration, browser accessibility checks, security gates and synthetic reliability workloads.

### CV bullet options

Use only bullets that accurately reflect your own contribution.

- Developed a risk-based test strategy linking 40 requirements to acceptance criteria, test evidence and residual risks.
- Implemented controlled TLS and end-to-end checks for certificate identity, destination pinning, traversal limits and report accuracy.
- Automated Playwright dashboard checks across three engines and four viewports, including axe-core accessibility and injection checks.
- Configured branch-aware quality gates with a 90% overall and per-module threshold, reaching 95.62% locally.
- Investigated fixture timing failures and documented deterministic corrections alongside bounded soak and replay evidence.


### 60-second introduction

This independent portfolio project explores how to verify a sitemap monitor that must handle stale content, unsafe destinations and incomplete results. The test strategy combines deterministic unit cases with local TLS servers, end-to-end monitoring and Playwright checks of the generated dashboard.

The local inventory contains 431 unique cases. Branch-aware coverage reached 95.62%, with all 28 production modules meeting the 90% threshold. A controlled five-minute soak also verified bounded queues and callback accounting. The project records the limits of those results, including a DNS cancellation risk and unverified hosted execution. The case study explains how the requirements, defects and evidence connect to the quality decisions.

### Three-minute technical walkthrough

**Context and risks**

The monitor checks sitemap freshness through a bounded HTTPS client. A successful response alone is insufficient. The application must validate the destination, parse the document safely and account for missing or stale timestamps. Nested indexes introduce cycles and resource limits. The requirements matrix connects those risks to acceptance criteria and evidence. It preserves partial and unrun requirements alongside passing results.

**Test design**

Unit tests isolate URL, XML and reporting decisions. Controlled integration tests generate a local CA and run actual TLS handshakes. The server observes the hostname and the socket ledger observes the destination. Tests reject expired, untrusted and wrong-host certificates, then exercise redirects and deadlines. E2E tests retain the production monitoring pipeline while injecting a restricted local destination policy.

The default selection contains 412 cases. The 13 browser cases are included in that count, and repeated across three engines. The performance and soak selections run separately so that ordinary regression remains practical.

**Browser and security evidence**

Playwright opens generated HTML at four viewport sizes. The responsive defect expanded a 320-pixel viewport to a document width of 8,169 pixels. A wrapping correction restored the intended width in the isolated replay. Axe also detected a 1.71:1 badge contrast issue. Automated checks cover the fix, while manual accessibility review remains open.

A concurrent replay test releases 16 identical signed requests through a barrier. It observes one acceptance and one injected delivery. Separate tests exercise local TLS callback delivery. Replay protection remains process-local.

**Reliability and decisions**

The local five-minute soak completed 600 signed requests, jobs and callbacks. The observed ACK p95 was 38.00 milliseconds, and the queue drained to zero. This paced workload does not establish maximum capacity. Process RSS and handle measurements were unavailable.

The four-slot DNS design bounds caller waiting and worker count. A blocked operating-system resolver can still occupy a slot indefinitely, so NET-08 remains partial. The risk register explains the available recovery and alternatives.

**Quality gates and next steps**

The configured workflows enforce coverage, static analysis, dependency and secret checks. Local checks passed, while Linux and hosted execution remain unverified. The next authorized step would review hosted evidence and residual risks before any publication decision.
