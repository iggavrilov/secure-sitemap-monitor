# Phase 06.3: Security automation

> Historical verification used the development naming. Commands and module paths are adapted to this publication candidate.

## Scope and baseline

The independent project started at `private-development-checkpoint` on `main`: 32 commits, 129 tracked files, clean tree, no remote. The Phase 06.2 baseline had 397 collected cases, 62 locked packages and 95.62% branch-aware coverage. No production monitoring code changed in this phase. No hosted workflow, Dependabot run, deployment, release, license creation or remote operation was performed.

## Workflow and policy

`.github/workflows/security.yml` runs on pushes to `main`, pull requests targeting `main`, manual dispatch and Mondays at 06:23 UTC. The weekly run checks changing advisory databases. It uses one Ubuntu 24.04 runner with Python 3.11 and a 35-minute timeout; actual runtime and billing depend on installation and network availability. Concurrency cancels older runs for the same PR or ref. Permissions are `contents: read`, checkout credentials are not persisted, and PRs use `pull_request` without secrets. No deployment or publishing steps exist.

The official [checkout](https://github.com/actions/checkout/commit/3d3c42e5aac5ba805825da76410c181273ba90b1), [setup-python](https://github.com/actions/setup-python/commit/6d4fd22b20465ccc0f7354476588e8df7c9ca0e0) and [upload-artifact](https://github.com/actions/upload-artifact/commit/cf430e030ddbb5b0abf93d22962f4752f3646cd9) commits are pinned by full SHA. Checkout fetches all history. Gitleaks 8.30.0 is downloaded from its [official release](https://github.com/gitleaks/gitleaks/releases/tag/v8.30.0); the Linux x64 archive is checked against the published SHA-256 `79a3ab579b53f71efd634f3aaf7e04a0fa0cf206b7ed434638d1547a2470a66e` before extraction and execution. No binary is committed. The checksum is a fixed trust anchor for this release; it is not a signature verification system.

Gitleaks scans all available Git history and an exact `git archive HEAD` snapshot. PR commits are included in the checked-out history. It uses default rules without broad exclusions, redacts output, and fails on findings or scanner errors. The self-test creates clean and synthetic secret fixtures in a temporary directory, checks exit codes, report presence and redaction, then removes the fixtures. Generated environments and browser caches are outside scan scope.

The exact development lock is installed and checked against installed distributions. `pip-audit` 2.10.1 runs separately against PyPI and OSV with TLS verification enabled. The gate checks every locked version, rejects missing or duplicate entries and malformed reports, and records timestamps, duration, tool version, exit status, findings and skips. Only the unpublished local package may be skipped by PyPI; OSV must account for it. Execution and service failures fail the job and are never reported as zero vulnerabilities. Audit evidence is a dated snapshot, not a guarantee about future advisories.

Bandit 1.9.4 scans `src` and both CI tools. The gate fails on medium or high severity **and** medium or high confidence. No global suppressions are used. The complete local review found seven low severity observations: B404/B603 concern subprocess imports and argument-array execution of fixed tools in CI; B105 is a false positive on a self-test result dictionary; B101 is an existing assertion guarding the validated lastmod invariant. Low findings are below the gate, not proof of absence of defects. Uploaded Bandit results contain only finding metadata, without source excerpts. The raw output stays in the runner temporary directory.

CycloneDX 9.0.2 generates and validates a reproducible JSON environment SBOM. The gate verifies application identity/version and every exact locked component. It includes the installed runtime, optional and development environment, without reliable grouping by extra in the generated inventory. It is not a vulnerability scan and does not cover browser executables or the vendored JavaScript asset. Generated reports remain ignored under `reports/security/`; the workflow uploads the named evidence artifact for 14 days even on failure. Summary results are derived from reports and step outcomes; missing evidence fails the gate.

Dependabot is configured for weekly pip updates and GitHub Actions updates, grouped where supported, with limits of five and three open PRs respectively. GitHub supports the `pyproject.toml` dependency declarations; the custom `.lock` file is not a supported pip manifest. Review each update and regenerate the exact lock in a clean Python 3.11 environment, retaining bootstrap pins, then rerun lock, audit and regression gates. Review and update action SHAs and version comments together. No automatic merging is configured. Dependabot execution is NOT RUN. See [GitHub's options](https://docs.github.com/en/code-security/reference/supply-chain-security/dependabot-options-reference) and [supported ecosystems](https://docs.github.com/en/enterprise-cloud@latest/code-security/reference/supply-chain-security/supported-ecosystems-and-repositories).

## Local verification

Windows, CPython 3.11.0. The lock grew from 62 to 86 exact third-party distributions; existing versions were retained. Editable install, lock comparison and `pip check` passed. Ruff lint and format, strict mypy, sdist/wheel build and offline CLI smoke passed. Both workflows passed actionlint 1.7.12; YAML parsing and separate Dependabot schema validation passed. Hosted and Linux execution remain NOT RUN.

PyPI and OSV each audited 86 locked packages with zero known vulnerabilities, exit 0. PyPI skipped the unpublished editable package; OSV also included it. Audit metadata and reports are in `reports/security/pip-audit-{pypi,osv}*.json`. Bandit had zero gated findings, and the validated CycloneDX 1.6 SBOM contains 87 components including the application inventory entry, with all 86 pins verified. Local scanner self-test passed clean input, synthetic detection and redaction. See `reports/security/` for evidence.

The final isolated non-browser run passed 387 tests in 32.24 s; the full default run passed 400 in 38.88 s. The 419 unique cases comprise 387 non-browser, 13 browser and 19 opt-in cases. The 26 quality tests and 21 new security tests passed separately. The initial concurrent non-browser run had one timing-sensitive socket assertion fail: the second request was counted by the client but had not reached the server before the deadline. The isolated reruns passed without source changes. Do not treat this as evidence of a production defect or suppress the test; rerun timing-sensitive checks without competing browser workloads.

Windows Chromium, Firefox and WebKit each passed 13 cases. The matching Playwright 1.66.1 builds are Chromium 161.0.8219.4, Firefox 162.0.1 and WebKit 27.2. The test-only axe-core 4.14.1 asset retains its verified npm tarball SHA-512 SRI `sha512-FHfa+lmNjQZfJz1q8wKqIDwC6DExcHt/pkjNQb09a3NPjCKg2rhu5qb2S4r76ASyFNNtuFooJpZe37OgudVGtQ==`. Python advisories do not audit browser binaries or JavaScript; no JavaScript vulnerability audit was performed. Production reports remain script free.

### Commands and provenance

The CI commands are in `security.yml`. Local equivalents used the project interpreter and the verified Windows Gitleaks binary:

```powershell
python -m tools.security_gate gitleaks-self-test --scanner $gitleaks
python -m tools.security_gate audit-run --service pypi --output-dir reports/security
python -m tools.security_gate audit-run --service osv --output-dir reports/security
python -m bandit -r src tools/quality_gate.py tools/security_gate.py -ll -ii -f json -o reports/security/bandit-raw.json
python -m bandit -r src tools/quality_gate.py tools/security_gate.py -ll -ii -f txt -o reports/security/bandit-raw.txt
python -m tools.security_gate bandit-sanitize --source reports/security/bandit-raw.json --output reports/security/bandit.json --text-output reports/security/bandit.txt
python -m cyclonedx_py environment --pyproject pyproject.toml --output-reproducible --validate --output-format JSON --output-file reports/security/sbom.cdx.json
python -m tools.security_gate sbom-check --report reports/security/sbom.cdx.json
```

All commands exited 0. PyPI ran 2026-12-24 05:10:15–05:10:26 UTC (11.062 s); OSV ran 05:10:26–05:10:57 UTC (30.078 s). Official Python packages: [pip-audit 2.10.1](https://pypi.org/project/pip-audit/2.10.1/), [Bandit 1.9.4](https://pypi.org/project/bandit/1.9.4/) and [CycloneDX 9.0.2](https://pypi.org/project/cyclonedx-bom/9.0.2/). Local Gitleaks 8.30.0 Windows archive SHA-256 matched the official published `54fe94f644b832dd08e8c3a5915efb3bfa862386d59fb27ca0792cb687a83573`; extracted executable SHA-256 was `9d08e3f5cfb35a98f230b97bcda24f8d3fc66363c91868ffc98dac0afebdcb72`. [actionlint 1.7.12](https://github.com/rhysd/actionlint/releases/tag/v1.7.12) Windows archive SHA-256 matched `cdc8643b2c8dc890c76ad16095da97e75f86572805cc3573cc13f31ea0f19127`. Neither executable is tracked. The Dependabot YAML also passed the [SchemaStore schema](https://json.schemastore.org/dependabot-2.0.json); this does not validate hosted behavior.

Gitleaks scanned all 17 intended files individually, then `git . --staged --redact=100`, `git . --log-opts=--all --redact=100`, and `dir` against an isolated extraction of `git archive HEAD`. All exited 0 with zero findings. The staged scan took 0.82 s, history scan 3.94 s (33 commits), and tracked snapshot scan 1.67 s. The evidence-derived local summary is `reports/security/security-summary.md`; it passed. These results are local, not hosted workflow results.

## Coverage

Branch-aware overall: 95.62%. All 28 modules meet 90%, including HTTP and Slack. Values below are from the non-browser coverage JSON.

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

## Defect register

| ID | Severity / requirement | Reproduction, cause and resolution |
|---|---|---|
| SEC-06.3-D1 | Medium; static analysis and failure handling | Run Bandit on the CI tools: B314 flagged stdlib XML parsing of JUnit. Expected hostile XML to be rejected; the parser could process entities. Replaced it with `defusedxml` and added an entity regression test. Repeated Bandit and regression checks; resolved. |
| QA-06.3-D1 | Low; regression reliability | Under concurrent browser and security workloads, `test_monitoring_deadline_across_nested_documents_is_limit_failure` observed the deadline before the second request reached the server. Expected both paths. Timing contention is suspected, not proven. An isolated rerun passed; no test or production behavior was changed. Monitor on hosted runners. |

## Original inventory and isolation

Phase 06.1 reported `00712b9750dc4bb78de09542d56cd7dd143834331bc739d9c38c343e75f29452`; Phase 06.2 reported `7ad0987c005b0bb419f5a4e8a77897c4bde8649a7ec59775ef140eecda7e99e0`. Both reported 2,294 records and identical source hashes. The Phase 06.1 report mentions normalized Windows file modes, but its exact script and serialized input are unavailable. The precise cause cannot be established; metadata, ordering or serialization differences can change a digest. Neither historical digest is rewritten. The Phase 06.2 method below reproduces its digest. Inventory is read only and includes hidden files and directories; the original project is never used for writes.

The canonical Windows inventory used sorted file and directory records with timestamps and SHA-256 file hashes. The exact local procedure remains in the private development evidence.

The Phase 06.2 closing inventory and the first and final Phase 06.3 checks match: 2,294 records, digest `7ad0987c005b0bb419f5a4e8a77897c4bde8649a7ec59775ef140eecda7e99e0`. The first fresh Phase 06.3 check occurred after initial implementation; the prior closing inventory supplies the starting evidence. `app.py`: `79EFF4C85C37D5585B088B8BB9A5872D5DB0A4826BEE6EDE629D87FB94AAFAD8`; `protected reference script`: `4A47E2E462FAC8F0137E5E56DB610A672875C7FBB90D715FB9993C72805083CC`. The independent root, interpreter, report and build paths resolve under `.`; security tools and temporary fixtures are outside the protected original. No artifacts were created in the original.

## Hosted verification and remaining work

On the first authorized hosted run, inspect the runner and Python versions, checksum verification, history and snapshot scans, synthetic self-test, both advisory services, Bandit export, SBOM validation, summary and artifact retention. Review failure behavior and each Phase 06.2 OS/browser cell. Verify Dependabot PRs and lock regeneration separately. Linux and GitHub-hosted execution are NOT RUN; NET-08 remains PARTIAL and process RSS/handle profiling, parallel isolation, native Safari and manual assistive technology remain open. Publication rights and owner risk acceptance are unconfirmed. No complete supply-chain or production security certification is implied.

Phase 06.4 may propose separately authorized, bounded opt-in performance, stress and soak workflows with reviewed resource budgets and retention. No such workflow is implemented here. Recommendation: **CONDITIONAL GO** for planning only, pending owner approval and hosted verification.
