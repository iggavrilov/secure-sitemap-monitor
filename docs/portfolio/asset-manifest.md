# Visual asset manifest

All paths are repository-relative. Dashboard screenshots use synthetic data from the production HTML renderer. No raw traces, certificates or benchmark files are committed. Review assets again before publication.

## Generation

From a development environment with the browser extra and matching Chromium installed:

```text
python -m playwright install chromium
python -m tools.portfolio_assets --coverage reports/portfolio/coverage.json --soak reports/performance/soak/benchmark.json --screenshots
```

Generate the coverage input with the non-browser command in the [README](../../README.md), or run the following commands.

```text
python -c "from pathlib import Path; Path('reports/portfolio').mkdir(parents=True, exist_ok=True)"
python -m pytest -q -m "not browser and not performance and not stress and not soak" --cov=secure_sitemap_monitor --cov-branch --cov-fail-under=90 --cov-report=json:reports/portfolio/coverage.json
python -m tools.quality_gate coverage --report reports/portfolio/coverage.json
```

Generate a new soak input with `python -m tools.performance_gate --profile soak`. New measurements will change the chart. The committed soak chart uses Phase 06.4 evidence.

For the historical responsive replay, the retained trace is required:

```text
python -m tools.portfolio_assets --coverage reports/portfolio/coverage.json --soak reports/performance/soak/benchmark.json --responsive-trace reports/browser/evidence/responsive-overflow-before-trace.zip
```

The replay reads the synthetic HTML snapshot into temporary storage and adds the documented CSS rule to a separate copy. The historical trace may be unavailable in a fresh checkout. The command also regenerates charts. Review all changes before committing.

## Screenshots

| Asset | Source and scope | Review |
| --- | --- | --- |
| [Desktop](../assets/screenshots/chromium-desktop.png) | Fresh production demo, Chromium 1440 × 900 | Synthetic, visually reviewed |
| [Tablet](../assets/screenshots/chromium-tablet.png) | Fresh production demo, Chromium 768 × 1024 | Synthetic, visually reviewed |
| [Mobile](../assets/screenshots/chromium-mobile.png) | Fresh production demo, Chromium 390 × 844 | Synthetic, visually reviewed |
| [Narrow](../assets/screenshots/chromium-narrow.png) | Fresh production demo, Chromium 320 × 700 | Synthetic, visually reviewed |
| [Before replay](../assets/screenshots/responsive-before-replay.png) | Replayed retained HTML, Chromium 320 × 700, HTML-03-D1 | Synthetic, visually reviewed |
| [After replay](../assets/screenshots/responsive-after-replay.png) | Same snapshot with wrapping rule, Chromium 320 × 700, HTML-03-D1 | Synthetic, visually reviewed |

Dashboard coverage is checked by [responsive tests](../../tests/browser/test_dashboard_responsive.py). The replay uses the retained trace as historical source and creates fresh screenshots. All six images were inspected for visible private data and layout. The initial viewport can end before the report footer.

## Charts

| Asset | Source evidence | Generation and review |
| --- | --- | --- |
| [Inventory](../assets/charts/test-inventory.svg) | Fresh pytest collection of non-overlapping marker selections | Generator runs collection; synthetic counts only, reviewed |
| [Coverage](../assets/charts/module-coverage.svg) | Branch-aware non-browser coverage JSON | Generator reads exact module percentages and 90% threshold; reviewed |
| [Local soak](../assets/charts/local-soak.svg) | Phase 06.4 soak benchmark JSON and [final CI report](../ci/phase06-final-ci-report.md) | Generator reads observed counts and latency; synthetic local workload, reviewed |

## Diagrams

The following Mermaid source is maintained directly in [visual overview](visual-overview.md). Review it against code and workflow changes. The diagrams contain synthetic roles and public component names.

| Diagram | Source and verification |
| --- | --- |
| Application architecture | CLI, execution, monitor, HTTP, policy and reporting modules |
| Monitoring lifecycle | Monitor traversal, URL policy, HTTP client and XML parser |
| Slack sequence | Flask adapter, authentication, replay, rate limiter, jobs and delivery |
| CI/CD | Three workflow files and Dependabot configuration |
| Test architecture | Test directories and pytest markers |
| Security controls | [Security design](../security.md) and implemented policy modules |

Validate Mermaid syntax locally with the isolated tooling below. GitHub rendering remains unverified.

```text
npm install --prefix reports/portfolio/mermaid-check --no-save --ignore-scripts mermaid@11.17.2 jsdom@26.1.0
node tools/validate_portfolio_mermaid.mjs reports/portfolio/mermaid-check
```
