# CI/CD architecture

## Stage plan

| Stage | Scope | Status |
|---|---|---|
| Phase 06.1 | Reproducible Windows/Python 3.11 CI, dependency-lock verification, lint, format, strict typing, non-browser tests, total and per-module branch-aware coverage, package build, CLI smoke checks, summaries, and evidence artifacts | Implemented locally; GitHub-hosted execution not run |
| Phase 06.2 | Windows/Ubuntu Python 3.11 regression matrix and Windows/Ubuntu × Chromium/Firefox/WebKit Playwright matrix | Implemented; local Windows passed; Linux and hosted execution not run |
| Phase 06.3 | Dedicated secret and dependency security automation, static analysis, SBOM and update monitoring | Implemented locally; hosted execution not run |
| Phase 06.4 | Manual performance, stress and soak workflow with bounded execution and evidence gates | Implemented locally, hosted verification pending |

## Event and job boundaries

The CI workflow runs on pushes to `main`, pull requests targeting `main`, and manual dispatch. Its bounded quality matrix uses `windows-2025` and `ubuntu-24.04`, both on Python 3.11. A separate six-cell browser matrix runs Chromium, Firefox, and WebKit on both operating systems. Both matrices use `fail-fast: false` so sibling jobs preserve their evidence. Concurrency cancels an older run for the same PR or ref. Fork pull requests use the regular `pull_request` event; workflow code receives no secrets and no write token. Checkout does not persist credentials.

Each quality job installs the committed exact development lock, verifies installed versions, runs `pip check`, Ruff lint/format, strict mypy, a marker-selected non-browser regression with branch-aware coverage, the per-module coverage gate, sdist/wheel builds, and offline CLI smoke checks. Each browser job installs only its selected Playwright engine and Ubuntu OS dependencies through the Playwright install command, then runs all 13 browser cases. It uploads JUnit, viewport screenshots, and failure screenshots/traces. Artifact names include OS and browser (and Python version for quality jobs), with 14-day retention.

Pull-request and main-branch push checks are distinct: feature-branch pushes do not trigger a second workflow alongside a pull request. Manual dispatch uses the same gates. This workflow has no schedule, deployment, release, or package-publishing behavior.

## Later automation boundaries

The manual `performance.yml` workflow runs bounded Windows profiles. See the [performance record](phase06-04-performance-workflows.md) and [final CI report](phase06-final-ci-report.md) for selection, limits and verification.

The separate `security.yml` workflow runs on main pushes, pull requests, dispatch and Mondays at 06:23 UTC. It gates Gitleaks, PyPI and OSV audits, Bandit and CycloneDX inventory checks, and retains redacted evidence for 14 days. Dependabot configuration requires hosted execution and manual lock maintenance. See the [Phase 06.3 record](phase06-03-security-automation.md).

- Pull-request checks are required review evidence once repository branch protection is configured by the owner; this workflow alone does not configure branch protection.
- Push checks validate merged `main` changes. Dispatch is for an owner-requested manual rerun.
- The Phase 06.2 workflow configuration does not establish Linux support by itself. Linux and hosted results remain unverified until each matrix cell passes on its actual hosted runner.
- PyPI/OSV audits and Gitleaks are configured in the separate Phase 06.3 workflow; hosted execution is unverified.
- Performance and soak workloads remain opt-in. Linux performance execution is unverified.
- CI artifacts are short-lived diagnostics, not releases. Future release automation must be a separately authorized, reviewed stage with ownership and publication rights established. No automatic deployment or release publication is planned here.
