# Phase 06.1 — CI foundation and automated quality gates

> Historical verification used the development naming. Commands and module paths are adapted to this publication candidate.

## Outcome and boundary

This phase adds a local GitHub Actions workflow and a cross-platform Python quality-gate utility. It does not configure a remote, push changes, run GitHub-hosted workflows, add a browser matrix, add scheduled checks, create a license, or alter production monitoring/security behavior. NET-08 remains PARTIAL, and the remaining open requirements and risks in the Phase 05.6 records remain unchanged.

The accepted starting point was `private-development-checkpoint` on `main`, with a clean tree, 122 tracked files, 27 commits, and no remote. The active interpreter was the project's `.venv` CPython 3.11.0. The 62 installed development distributions exactly matched `requirements-dev.lock`; `pip check` passed. The non-browser marker selection collected 340 cases out of 372 total, excluding 13 browser cases plus 19 opt-in performance/stress/soak cases.

All changes and generated evidence are under the independent project at `.`. Its resolved path is a normal directory. The original project the protected reference project was read-only: before and after this phase, its complete 2,294-record inventory matched with SHA-256 `00712b9750dc4bb78de09542d56cd7dd143834331bc739d9c38c343e75f29452`. Its `app.py` SHA-256 remained `79EFF4C85C37D5585B088B8BB9A5872D5DB0A4826BEE6EDE629D87FB94AAFAD8`; `protected reference script` remained `4A47E2E462FAC8F0137E5E56DB610A672875C7FBB90D715FB9993C72805083CC`. The project `.venv`, `build`, `dist`, and `reports` directories are all under the independent project and ignored. The actionlint archive and binary are under the Windows temporary directory, outside both projects. No files or temporary artifacts were created inside the original project.

## Workflow

`.github/workflows/ci.yml` runs on pushes to `main`, pull requests targeting `main`, and manual dispatch. It runs one `windows-latest` job with CPython 3.11 and a 30-minute timeout. Windows is the only initial runner because the accepted project evidence is Windows 10 / CPython 3.11.0. This establishes no Linux, macOS, other Python-version, or GitHub-hosted execution result.

The job uses [`actions/checkout` v7.0.1](https://github.com/actions/checkout/releases/tag/v7.0.1) at `3d3c42e5aac5ba805825da76410c181273ba90b1`, [`actions/setup-python` v7.1.0](https://github.com/actions/setup-python/releases/tag/v7.1.0) at `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0`, and [`actions/upload-artifact` v7.0.2](https://github.com/actions/upload-artifact/releases/tag/v7.0.2) at `cf430e030ddbb5b0abf93d22962f4752f3646cd9`. These are complete immutable commit references checked against the official release and commit records. Checkout sets `persist-credentials: false`. The only workflow token permission is `contents: read`; no secrets or write scopes are used. The Node 24 actions require a current GitHub-hosted runner; self-hosted runners are not supported by this workflow.

`setup-python` caches pip downloads with a cache key derived from OS, Python, and `requirements-dev.lock`. The cache contains only packages from the public exact lock, not credentials or generated sensitive artifacts. The lock is installed as-is. The local editable project is installed with `--no-deps --no-build-isolation`, so package installation cannot silently resolve or upgrade project dependencies. Browser Python packages remain in the existing development lock, but browser tests are deselected and no Playwright browser binary is installed in this job.

The workflow sequence is dependency installation and consistency, Ruff lint, Ruff format check, strict mypy, a 365-case non-browser regression with branch-aware 90% total coverage, a per-module 90% gate, sdist/wheel build, and installed CLI help/version/config/offline-demo smoke checks. The explicit test selection is:

```powershell
python -m pytest -q -o junit_family=legacy -m "not browser and not performance and not stress and not soak" `
  --cov=secure_sitemap_monitor --cov-branch --cov-fail-under=90 `
  --cov-report=term-missing `
  --cov-report=xml:reports/ci/coverage.xml `
  --cov-report=json:reports/ci/coverage.json `
  --junitxml=reports/ci/junit.xml
```

This keeps unit, integration, controlled HTTP/TLS, local Slack, and monitoring E2E tests. The suite does not run browser binaries, live monitor targets, real Slack endpoints, or public receivers. Performance, stress, and soak markers are explicit opt-in profiles and are excluded.

## Per-module coverage and failure behavior

`tools.quality_gate coverage` consumes coverage.py's machine-readable JSON, verifies its shape and every expected production source module, and applies the existing branch-aware `percent_covered` result to the package total and each module. A package-wide pass cannot hide a module below 90%. Missing files/modules, malformed or invalid percentages, overall under-threshold coverage, and module under-threshold coverage all fail closed. The HTTP client and all Slack modules are included because every production module under `src/secure_sitemap_monitor` is checked.

`tests/unit/test_quality_gate.py` exercises exact-threshold pass behavior, total and individual-module failures, missing modules, invalid data, missing/invalid reports, and summary behavior for failed commands and absent artifacts. Subprocess execution uses argument arrays without a shell. Workflow steps retain ordinary failing exit codes; no `continue-on-error` is used. The final step always writes a summary from actual step outcomes and JUnit/coverage/build artifacts. Missing required reports or distributions make that step fail as well as recording the missing evidence.

## Outputs and summaries

Generated evidence stays under ignored `reports/ci/`; distributions stay under ignored `dist/`. The workflow uploads JUnit XML, coverage XML/JSON, the actual-result Markdown summary, sdist, and wheel for 14 days when files exist. It uploads neither virtual environments nor certificates, keys, credentials, environment dumps, or browser traces. No package is published.

The job summary derives the test/pass/fail/error/skip counts from JUnit, coverage from coverage.py JSON, module totals from the new gate, and check status from GitHub step outcomes. Failed checks remain failures; the summary does not hardcode success.

## Local validation and Phase 06.1 execution

Static validation uses the official `actionlint` v1.7.12 Windows release binary, downloaded outside the repository and checked against the release-published SHA-256 `cdc8643b2c8dc890c76ad16095da97e75f86572805cc3573cc13f31ea0f19127`. `actionlint` parsed and validated `.github/workflows/ci.yml` successfully. Static validation checks workflow YAML, event/job structure, expressions, action references, permissions, and shell usage; it is not equivalent to a hosted workflow run.

Run the same core commands after installing the exact development lock and the project editable:

```powershell
python -m tools.quality_gate lock
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m mypy src
python -m pytest -q -o junit_family=legacy -m "not browser and not performance and not stress and not soak" --cov=secure_sitemap_monitor --cov-branch --cov-fail-under=90 --cov-report=term-missing --cov-report=xml:reports/ci/coverage.xml --cov-report=json:reports/ci/coverage.json --junitxml=reports/ci/junit.xml
python -m tools.quality_gate coverage --report reports/ci/coverage.json
python -m build --sdist --wheel --no-isolation
python -m tools.quality_gate cli-smoke --output-dir reports/ci
```

## Validation record

The workflow file passed `actionlint` v1.7.12. The official Windows/386 archive was downloaded outside the repository, matched its published SHA-256 `cdc8643b2c8dc890c76ad16095da97e75f86572805cc3573cc13f31ea0f19127`, and reported version 1.7.12. This is local static workflow validation, not a GitHub-hosted run.

The actual workflow-equivalent command sequence passed on Windows / CPython 3.11.0:

| Check | Local result |
|---|---|
| Editable install | PASS; local project installed with `--no-deps --no-build-isolation --editable .` |
| Lock consistency and `pip check` | PASS; 62/62 exact third-party pins, no missing/extra/version differences |
| Ruff lint and format | PASS; full repository lint clean, 105 files already formatted |
| Strict mypy | PASS; 28 source modules |
| Non-browser workflow regression | PASS; 365 passed, 0 failed/errors/skipped, 32 deselected, 31.88 seconds |
| Branch-aware total coverage | PASS; 95.62% against 90% |
| Per-module coverage | PASS; every one of 28 production modules meets 90% |
| Quality-gate failure tests | PASS; 25/25, including boundary, invalid/missing coverage, total/module failures, failed check propagation, and missing artifact behavior |
| Full default regression | PASS; 378 passed, 0 failed/errors/skipped, 19 opt-in performance/stress/soak cases deselected, 42.89 seconds. The default run includes the 13 Chromium browser cases. |
| Performance/stress profile | PASS; 18 passed, 379 other collected cases deselected, 52.85 seconds |
| Soak profile | PASS; 1 passed, 396 other collected cases deselected, 300.99 seconds |
| Source distribution and wheel | PASS; `secure_sitemap_monitor-0.1.0.dev0.tar.gz` and `secure_sitemap_monitor-0.1.0.dev0-py3-none-any.whl` |
| CLI | PASS; help, version, `config/example.toml` validation, and offline JSON demo. The demo's synthetic unhealthy result intentionally returns exit 1 and is checked as expected. |

The 397-case collected inventory consists of 365 non-browser cases, 13 browser cases, and 19 opt-in performance/stress/soak cases. JUnit XML and branch-aware coverage XML/JSON are under ignored `reports/ci/`. The result-derived local summary is `reports/ci/quality-gate-summary.md`; module detail is generated from the actual coverage JSON.

Branch-aware coverage by production module from the non-browser workflow-equivalent run:

| Module | Coverage | Module | Coverage |
|---|---:|---|---:|
| `secure_sitemap_monitor.__init__` | 100.00% | `secure_sitemap_monitor.slack.__init__` | 100.00% |
| `secure_sitemap_monitor.cli` | 93.62% | `secure_sitemap_monitor.slack.app` | 93.06% |
| `secure_sitemap_monitor.config` | 93.50% | `secure_sitemap_monitor.slack.auth` | 100.00% |
| `secure_sitemap_monitor.demo` | 93.18% | `secure_sitemap_monitor.slack.commands` | 100.00% |
| `secure_sitemap_monitor.errors` | 100.00% | `secure_sitemap_monitor.slack.config` | 92.68% |
| `secure_sitemap_monitor.execution` | 100.00% | `secure_sitemap_monitor.slack.delivery` | 95.06% |
| `secure_sitemap_monitor.freshness` | 94.59% | `secure_sitemap_monitor.slack.jobs` | 98.53% |
| `secure_sitemap_monitor.http_client` | 98.01% | `secure_sitemap_monitor.slack.rate_limit` | 96.77% |
| `secure_sitemap_monitor.models` | 100.00% | `secure_sitemap_monitor.slack.replay` | 94.59% |
| `secure_sitemap_monitor.monitor` | 95.91% | `secure_sitemap_monitor.slack.responses` | 100.00% |
| `secure_sitemap_monitor.reporting.__init__` | 100.00% | `secure_sitemap_monitor.url_policy` | 94.87% |
| `secure_sitemap_monitor.reporting.console` | 100.00% |  |  |
| `secure_sitemap_monitor.reporting.files` | 90.91% |  |  |
| `secure_sitemap_monitor.reporting.html_report` | 100.00% |  |  |
| `secure_sitemap_monitor.reporting.json_report` | 90.32% |  |  |
| `secure_sitemap_monitor.reporting.models` | 95.60% |  |  |
| `secure_sitemap_monitor.sitemap` | 93.63% |  |  |

PyPI audit completed with zero known vulnerabilities among 62 auditable third-party distributions; its JSON records the local editable project as one skipped dependency because it is not published. OSV completed with zero known vulnerabilities across 63 returned dependency entries including the local project. Audit JSON is under ignored `reports/qa/phase061-pip-audit-*.json`. The audits do not cover browser binaries or the checked-in axe-core JavaScript asset. Dedicated automated auditing is still planned for Phase 06.3.

Gitleaks v8.30.0 (verified SHA-256 `9d08e3f5cfb35a98f230b97bcda24f8d3fc66363c91868ffc98dac0afebdcb72`) reported zero findings in the complete intended snapshot, each exact staged change group, the complete local Git history, and the exact committed tracked snapshot. The machine-readable reports are ignored under `reports/qa/phase061-gitleaks-*.json`. The intended and tracked snapshots each contain 128 files after the final local commits.

GitHub-hosted workflow execution is **NOT RUN**. No remote is configured and no GitHub repository was modified.

## Later phases

Phase 06.2 should add Linux validation and then a reviewed OS/Python matrix, plus browser jobs and Playwright binaries. It must not claim platform support until those jobs pass. Phase 06.3 should add a dedicated security and dependency workflow, retaining audit boundaries for browser binaries and JavaScript dependencies. Phase 06.4 should add separately bounded performance/stress/soak automation. The architecture and job relationships are documented in [architecture.md](architecture.md).
