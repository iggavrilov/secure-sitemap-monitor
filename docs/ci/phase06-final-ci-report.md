# Phase 06 final CI/CD report

> Historical verification used the development naming. Commands and module paths are adapted to this publication candidate.

## Decision

Local CI implementation is complete. The recommendation for Phase 07 is **CONDITIONAL GO** for portfolio documentation planning, subject to explicit owner approval. GitHub-hosted and Linux execution remain unverified. Public release and production deployment require separate decisions, publication-rights confirmation and owner acceptance of residual risks.

## Baseline and boundaries

The accepted baseline was `private-development-checkpoint` on `main`, with 33 commits, 134 tracked files, a clean tree and no remote. The protected original was read only. The Phase 06.3 canonical inventory matched before implementation, including 2,294 records and both source hashes. The final check is recorded in the completion checkpoint.

## Architecture

| Workflow | Trigger | Jobs and evidence |
|---|---|---|
| `ci.yml` | Main push, PR to main, dispatch | Windows and Ubuntu quality jobs, six OS/browser jobs, 90% coverage gates, builds and smoke checks |
| `security.yml` | Main push, PR to main, dispatch, Monday 06:23 UTC | Ubuntu secret scans, PyPI and OSV audits, Bandit, CycloneDX and evidence summary |
| `performance.yml` | Dispatch only | Windows bounded performance and stress, soak or both, with JUnit and benchmark evidence |

All jobs use Python 3.11, the exact development lock, immutable action pins, read-only contents permission and bounded timeouts. Browser matrix jobs install their selected Playwright engine. Artifact retention is 14 days. Dependabot monitors pip declarations and GitHub Actions weekly. The custom lock requires manual regeneration and review. Hosted Dependabot execution remains unverified. The performance workflow is described in the [performance record](phase06-04-performance-workflows.md).

Quality, security and performance jobs write evidence summaries. Browser jobs retain JUnit, screenshots and failure traces for per-engine review. No workflow publishes packages or deploys the application.

## Changed files

The new files are `.github/workflows/performance.yml`, `tools/performance_gate.py`, `tests/unit/test_performance_gate.py`, `docs/ci/phase06-04-performance-workflows.md` and this report. The CI and security workflows were updated for the browser step label and Bandit scope. The three performance test files for DNS, monitoring and Slack received fixture corrections. The README, changelog, CI architecture, QA strategy, defect register, risk register and security design were updated. The dependency lock and production code are unchanged.

## Local evidence

Local verification uses Windows and CPython 3.11.0. Performance runs exclude coverage instrumentation. The workload and security reports live under ignored `reports/performance/` and `reports/security/`. Regression reports live under `reports/ci/` and browser reports under `reports/browser/`.

The performance and stress profile passed 18 cases in 47.87 seconds, with the soak case deselected. The wrapper completed in 48.84 seconds. The benchmark contains 12 measurements. The first two attempts failed for the fixture reasons in the defect register.

| Workload | Local observation |
|---|---|
| XML, 100 / 1,000 / 10,000 / 50,000 entries | Median 0.0107 / 0.1207 / 1.5979 / 11.7866 seconds. Peak traced memory 0.106 / 0.666 / 5.605 / 27.504 MiB. Three samples per size after warmup. |
| Monitor, 1 / 2 / 4 / 8 workers | Nine requests and eight entries per run. Peak handlers 1 / 2 / 4 / 8. Durations 0.2185 / 0.1180 / 0.0727 / 0.0462 seconds. |
| Report, 10 / 500 targets | Median 0.0094 / 0.3826 seconds. Traced peaks 0.269 / 5.207 MiB. No temporary files remained. |
| Slack load | Six of 24 unique requests accepted, 18 busy rejections, one accepted replay and seven callbacks. Peak workers two, queue depth four, p95 ACK 1.558 seconds. |
| DNS recovery | Four occupied slots, 100 additional rejections in 0.0013 seconds, no extra workers and zero workers after release. Subsequent monitor and callback succeeded. |
| Five-minute soak | One case passed in 300.55 seconds. The wrapper took 301.77 seconds. The paced workload completed 600 signed requests, 600 jobs and 600 local callbacks over 299.53 seconds. Twelve synthetic faults produced safe responses. ACK p50 / p95 / maximum were 10.81 / 38.00 / 68.47 ms. Queue depth after drain was zero and both workers were alive. |

These timings describe this machine and synthetic input. The original assertions enforce workload limits and safety checks. They do not establish production throughput. The raw reports are in `reports/performance/performance-stress/` and `reports/performance/soak/`.

The soak recorded five active threads throughout. Traced current memory rose from 152 bytes to about 3.13 MB. RSS and handle counters returned unavailable values. The measurements cannot establish process memory growth or rule out leaks.

## Regression and coverage

The collection contains 431 unique cases. The default suite passed 412 and deselected 19 extended cases. The non-browser suite passed 399 and deselected 32. The remaining inventory contains 13 browser cases, 18 performance and stress cases and one soak case. The 26 quality, 21 security and 12 performance gate tests are included in the non-browser total. Each Windows browser passed its 13 cases. Repeated engine runs do not add unique cases. No final run failed or skipped a selected case.

Overall branch-aware coverage was 95.62%. All 28 production modules passed the 90% floor. The values below come from the non-browser coverage gate.

| Module under `secure_sitemap_monitor` | Coverage |
|---|---:|
| `__init__` | 100.00% |
| `cli` | 93.62% |
| `config` | 93.50% |
| `demo` | 93.18% |
| `errors` | 100.00% |
| `execution` | 100.00% |
| `freshness` | 94.59% |
| `http_client` | 98.01% |
| `models` | 100.00% |
| `monitor` | 95.91% |
| `reporting.__init__` | 100.00% |
| `reporting.console` | 100.00% |
| `reporting.files` | 90.91% |
| `reporting.html_report` | 100.00% |
| `reporting.json_report` | 90.32% |
| `reporting.models` | 95.60% |
| `sitemap` | 93.63% |
| `slack.__init__` | 100.00% |
| `slack.app` | 93.06% |
| `slack.auth` | 100.00% |
| `slack.commands` | 100.00% |
| `slack.config` | 92.68% |
| `slack.delivery` | 95.06% |
| `slack.jobs` | 98.53% |
| `slack.rate_limit` | 96.77% |
| `slack.replay` | 94.59% |
| `slack.responses` | 100.00% |
| `url_policy` | 94.87% |

The final non-browser run took 31.59 seconds and the default run took 45.46 seconds. Chromium, Firefox and WebKit took 9.72, 32.15 and 14.55 seconds respectively. Editable installation, exact lock comparison, `pip check`, Ruff lint and format, strict mypy, CLI smoke and both package builds passed. Exact commands, exit codes and elapsed times are in `reports/ci/phase064/`, `reports/ci/phase064-final2/` and their check logs.

## Security and workflow validation

PyPI and OSV each reported zero known vulnerabilities across 86 locked packages. PyPI skipped the unpublished editable project and OSV included it. Both audits exited zero. The validated CycloneDX 1.6 inventory contains 87 components and matches all 86 pins. The Gitleaks synthetic detection and redaction self-test passed.

Bandit found zero issues at the configured medium or high severity and confidence gate. The unfiltered scan found ten low severity observations. Seven carry forward from Phase 06.3. The three new observations concern importing subprocess, launching pytest and invoking the Windows system taskkill utility during timeout cleanup. Both commands use argument arrays and the executable paths are controlled. The existing B105 self-test dictionary finding and B101 invariant assertion remain reviewed. No suppressions were added.

All three workflows passed YAML parsing and actionlint 1.7.12. The Dependabot configuration passed the SchemaStore schema. Manual choices, read-only permissions, checkout credential handling, timeouts, artifact names and paths were reviewed. The existing action SHAs and verified tool binaries were reused. Local security commands, durations and exit codes are in `reports/security/phase064/checks.jsonl`. Hosted execution remains NOT RUN.

The performance gate tests cover failed performance, stress and soak cases, missing or invalid evidence, wrong selection, timeout cleanup, launch failure and the combined profile. The timeout cleanup test uses a controlled process double. The two actual workload profiles passed independently. Their generated summaries include observations from the validated benchmark files.

Gitleaks 8.30.0 scanned the 17 intended files and both staged changesets without findings. The complete 35-commit history passed in 4.02 seconds. The exact committed archive passed in 1.56 seconds. The evidence-derived security summary passed. Scan reports are under `reports/security/phase064/`.

## Protected project and workspace

The canonical Phase 06.3 inventory was checked before and after implementation. Both checks returned 2,294 records and SHA-256 `7ad0987c005b0bb419f5a4e8a77897c4bde8649a7ec59775ef140eecda7e99e0`. The `app.py` hash remained `79EFF4C85C37D5585B088B8BB9A5872D5DB0A4826BEE6EDE629D87FB94AAFAD8` and `protected reference script` remained `4A47E2E462FAC8F0137E5E56DB610A672875C7FBB90D715FB9993C72805083CC`. No artifacts were created inside the original. The earlier Phase 06.1 digest discrepancy remains partly explained because its exact serialization is unavailable.

The project root and interpreter resolve under `.`. Performance, browser and security evidence resolve under its ignored `reports` directory. Synthetic test certificates are created in the Windows temporary directory and removed by the fixture. The verified Gitleaks and actionlint executables remain outside both projects. No project Python processes remained after the checks.

## Defect register

| ID | Severity | Evidence and resolution |
|---|---|---|
| PERF-06.4-D1 | Medium, test reliability | Run `python -m tools.performance_gate --profile performance-stress` after the fixed date has aged beyond 24 hours. Five cases expected fresh results from the December 23 date and received stale results. The fixture used a calendar date tied to the original run. Generate current UTC timestamps for monitoring and DNS fixtures and repeat the profile. Production code and acceptance limits remain unchanged. Initial evidence is under `reports/performance/initial-failure/`. |
| PERF-06.4-D2 | Medium, test reliability | A replay burst crossed a second boundary and two requests were accepted. The test signed each copy with a separate timestamp, creating distinct fingerprints. Reuse one signed header set for the identical burst. Repeat the profile with the existing single-acceptance assertion. Evidence is under `reports/performance/replay-failure/`. |

## First hosted run

Run only after owner authorization. Check the following evidence before signing off.

1. Confirm both quality jobs install Python 3.11, match all 86 locked packages, pass `pip check`, lint, typing, builds and CLI smoke. Each OS must independently pass 90% overall and per-module coverage.
2. Inspect all six browser jobs. Confirm selected engine installation, 13 passing cases per cell, local screenshots and unique artifacts. Review any failure traces.
3. Check the security job for checksum verification, clean history and tracked scans, scanner self-test, both advisory services, Bandit policy and the 87-component SBOM. Review the summary and retained evidence. A service outage fails the gate.
4. Dispatch `performance-stress` and `soak` separately, then consider `all` when useful. Confirm exact selections, benchmark and gate files, the five-minute paced workload, completed callbacks and drained queue. Review failures and runtime bounds.
5. Confirm each artifact is downloadable, uniquely named and retained for 14 days. Review job summaries and ensure failed steps remain failed. Inspect Dependabot PRs when available and update the lock deliberately.
6. For a hosted-only failure, retain the job logs and evidence, identify the runner image and dependency versions, reproduce the smallest affected job locally where possible, and record the defect before changing a gate. Rerun affected jobs after a justified fix. Keep hosted status pending until actual results exist.

## Risks and boundaries

NET-08 remains PARTIAL. A blocked OS resolver can retain a slot. Process RSS and handle measurements may be unavailable and traced Python memory cannot establish process leak freedom. Browser binaries and test-only axe-core JavaScript lie outside Python advisory audits. The historical inventory digest difference remains partly explained. Parallel isolation, native Safari, manual assistive technology and other Phase 05 open requirements remain open. Linux, GitHub-hosted and Dependabot execution are NOT RUN. No remote, release, license, deployment or publication-rights confirmation was created.

## Phase 07 evidence inventory

Use the workflow files, the three Phase 06 reports, this report, the [Phase 05 QA report](../qa/phase05-06-final-qa-report.md), [traceability matrix](../qa/requirements-traceability-matrix.md), and [risk register](../qa/residual-risk-register.md). Local benchmark JSON, JUnit, coverage, audit summaries and browser screenshots provide supporting evidence. Review generated artifacts for sensitive data before sharing. Phase 07 may organize approved evidence and explain the architecture after owner authorization.
