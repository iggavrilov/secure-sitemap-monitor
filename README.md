# Secure Sitemap Monitor — Python Sitemap Monitoring & Quality Engineering Framework

An independent Python portfolio project for checking sitemap freshness and producing actionable reports. It combines a bounded HTTPS monitoring engine with automated functional, security, browser and reliability testing. The name does not imply affiliation with UFC or any website operator.

## Project overview

Sitemaps can contain nested indexes, stale or missing timestamps, duplicate URLs and unsafe destinations. The monitor validates configuration, traverses permitted sitemap documents within resource budgets and reports target health in console, JSON or standalone HTML. Page URLs are counted without being fetched. An offline demo exercises the reporting pipeline with synthetic data.

## Quality engineering highlights

The accepted hosted verification covered Windows Server 2025 and Ubuntu 24.04 with Python 3.11. Test selections overlap and browser runs repeat the same cases.

| Evidence | Verified result |
| --- | --- |
| Regression | 399 non-browser cases passed on each platform across four CI runs |
| Coverage | 95.67% Ubuntu and 95.62% Windows combined branch-aware; all 28 modules met 90% |
| Browser automation | 13 cases per Chromium, Firefox and WebKit cell on both platforms |
| Extended testing | 18 performance/stress cases and one five-minute soak passed |
| Security | Gitleaks, PyPI/OSV audits, Bandit gates and SBOM validation passed |

See [GitHub Actions](https://github.com/iggavrilov/secure-sitemap-monitor/actions) for hosted results. The [CI report](docs/ci/phase06-final-ci-report.md) records earlier local evidence. Automated checks do not establish complete security or accessibility conformance.

## Dashboard preview

![Synthetic sitemap dashboard at desktop width](docs/assets/screenshots/chromium-desktop.png)

Explore the [visual overview](docs/portfolio/visual-overview.md) for mobile views, architecture, security controls, test evidence and local performance observations. See the [QA engineering case study](docs/portfolio/qa-engineering-case-study.md) and [interview guide](docs/portfolio/interview-guide.md) for engineering decisions and evidence.

## Application capabilities

- Configurable HTTPS sitemap targets, DNS address validation and destination pinning with TLS certificate verification.
- Bounded recursive traversal, protected XML parsing, timestamp freshness and duplicate analysis.
- Console, JSON and standalone HTML reporting, with deterministic offline demonstrations.
- Optional authenticated Slack slash commands with authorization, replay and rate controls, bounded jobs and restricted callbacks.

## Technology stack

| Purpose | Technologies |
| --- | --- |
| Application | Python 3.11+, urllib3, defusedxml, optional Flask |
| Test automation | pytest, pytest-cov, Playwright, test-only axe-core |
| Code quality | Ruff, strict mypy, overall and per-module coverage gates |
| Security | Gitleaks, pip-audit, Bandit, CycloneDX, Dependabot configuration |
| CI/CD | GitHub Actions, actionlint, Windows and Ubuntu workflow configuration |

## Quick Start

Use Python 3.11 or newer. From the repository root, create and activate a virtual environment.

Windows PowerShell

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
```

Ubuntu shell

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

Check the CLI and validate the synthetic configuration offline.

```text
secure-sitemap-monitor --help
secure-sitemap-monitor --version
secure-sitemap-monitor validate-config --config config/example.toml
secure-sitemap-monitor demo
```

Create a local output directory and generate reports without network access.

```text
python -c "from pathlib import Path; Path('reports/demo').mkdir(parents=True, exist_ok=True)"
secure-sitemap-monitor demo --format html --output reports/demo/dashboard.html
secure-sitemap-monitor demo --format json --output reports/demo/report.json
```

The demo intentionally returns exit code 1 because its synthetic targets include failures. Output files are protected from overwrite unless `--force` is supplied. Validation returns 0 when valid. CLI usage errors return 2, operational failures 3 and interruption 130. No Slack credentials are needed.

To monitor a real sitemap, edit a copy of [config/example.toml](config/example.toml) with an HTTPS sitemap you are authorized to access, then run `secure-sitemap-monitor validate-config --config PATH` and `secure-sitemap-monitor run --config PATH --format json`. Network access occurs during `run`. Use `demo` for offline examples.

## Automated testing

Install development and browser extras for the full test toolchain. Browser binaries are installed separately.

```text
python -m pip install -e ".[dev,browser,slack]"
python -m playwright install chromium firefox webkit
```

For repeatable development environments, install `requirements-dev.lock` and then the editable project with `--no-deps --no-build-isolation`. Browser system dependencies may require additional setup on Linux.

```text
python -m pytest -q
python -m pytest -q -m "not browser and not performance and not stress and not soak"
python -m pytest -q -m "not browser and not performance and not stress and not soak" --cov=secure_sitemap_monitor --cov-branch --cov-fail-under=90 --cov-report=json:reports/coverage.json
python -m tools.quality_gate coverage --report reports/coverage.json
python -m pytest -q tests/browser --browser chromium
python -m pytest -q tests/browser --browser firefox
python -m pytest -q tests/browser --browser webkit
python -m tools.performance_gate --profile performance-stress
python -m tools.performance_gate --profile soak
python -m pytest -q tests/unit/test_quality_gate.py
python -m pytest -q tests/unit/test_security_gate.py
python -m pytest -q tests/unit/test_performance_gate.py
```

The default selection excludes performance, stress and soak. Browser tests use local generated reports, intercepted external requests and automated accessibility checks. Automated checks do not establish full accessibility conformance.

## CI/CD and quality gates

| Configuration | Purpose |
| --- | --- |
| [CI](.github/workflows/ci.yml) | Main pushes, pull requests and manual runs. Windows/Ubuntu regression and six OS/browser cells, coverage gates, builds and smoke checks. |
| [Security](.github/workflows/security.yml) | Push, pull request, manual and weekly audits. Secret scans, Python advisories, Bandit and SBOM checks. |
| [Performance](.github/workflows/performance.yml) | Manual bounded performance/stress, soak or combined profiles. |
| [Dependabot](.github/dependabot.yml) | Weekly dependency update configuration, with manual lock maintenance. |

Hosted Windows and Ubuntu quality and browser jobs, security checks, and the manual performance and soak profiles passed during Phase 08.4. Workflows retain named evidence artifacts for 14 days. Dependabot update proposals require review and lock regeneration.

## Security engineering

HTTPS-only requests use public-address validation and pinned destinations with TLS hostname verification. Redirects are revalidated and bounded. XML parsing prohibits DTDs and entities. Slack verifies signatures and authorization, limits replay and request rates, bounds queues and restricts callbacks to the standard Slack hook host. Reports escape HTML and redact sensitive URL values.

The local Bandit scan had zero gated findings and ten reviewed low-severity observations. Python audits exclude browser binaries and test-only JavaScript. See the [security design](docs/security.md) for scope and residual risks.

## Performance and reliability

The hosted Windows performance/stress profile passed in 28.985 seconds. A controlled five-minute soak completed 600 signed requests, 600 jobs and 600 local HTTPS callbacks. Hosted ACK p95 was 9.5384 ms and queue depth after drain was zero. The [final CI report](docs/ci/phase06-final-ci-report.md) records earlier local profiles. These observations describe synthetic local workloads and do not establish production capacity or an SLA. Process RSS and OS handle measurements were unavailable.

## Repository structure

```text
src/secure_sitemap_monitor/  Application, reporting and optional Slack adapter
tests/                    Unit, integration, E2E, browser and performance tests
tools/                    Quality, security and performance gates
config/                   Synthetic example configuration
docs/qa/                  QA evidence, traceability, defects and risks
docs/ci/                  CI/CD architecture and verification reports
.github/workflows/        CI, security and manual performance workflows
pyproject.toml            Package and tool configuration
README.md                 Project entry point
SECURITY.md               Security reporting guidance
CONTRIBUTING.md           Development guidance
```

## Documentation

| Topic | Documents |
| --- | --- |
| Design | [Application architecture](docs/architecture.md), [security](docs/security.md), [Slack integration](docs/slack-integration.md), [report schema](docs/report-schema.md) |
| Quality | [QA strategy](docs/qa-strategy.md), [final QA report](docs/qa/phase05-06-final-qa-report.md), [execution summary](docs/qa/test-execution-summary.md) |
| Risk and traceability | [Requirements matrix](docs/qa/requirements-traceability-matrix.md), [defect register](docs/qa/defect-register.md), [residual risks](docs/qa/residual-risk-register.md) |
| Automation | [CI architecture](docs/ci/architecture.md), [final CI report](docs/ci/phase06-final-ci-report.md), [performance results](docs/qa/phase05-05-performance-reliability.md), [performance workflows](docs/ci/phase06-04-performance-workflows.md) |

## Known limitations and project status

NET-08 remains PARTIAL. Python cannot forcibly cancel an in-flight OS resolver call, and occupied resolver slots may remain unavailable until calls return. Parallel isolation, native Safari and manual assistive-technology verification remain open. Hosted Windows and Ubuntu CI passed. Dependabot proposals require manual review. Process-level RSS/handle profiling is unavailable. No production deployment has been performed.

This is an independent portfolio implementation with no UFC affiliation or endorsement. The owner has declared that they hold the necessary publication and licensing rights. This is an owner declaration, not an independent legal determination. The owner has accepted NET-08 for demonstration and portfolio use only. Production deployment is not authorized. Other residual risks remain open.

## Licensing and compatibility

The independently authored project is available under the [MIT License](LICENSE). The test-only axe-core asset retains its separate [MPL-2.0 license](tests/browser/assets/LICENSE). Other dependencies retain their own terms.

The distribution and import namespace are `secure-sitemap-monitor` and `secure_sitemap_monitor`. The primary command is `secure-sitemap-monitor`. The existing `sitemap-monitor` command remains available as an alias. Configuration and the default Slack command remain compatible. Python imports using the former namespace need to be updated.
