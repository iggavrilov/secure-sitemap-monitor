# Phase 06.2 — Cross-platform and Playwright CI

> Historical verification used the development naming. Commands and module paths are adapted to this publication candidate.

## Scope and result

This phase extends the Phase 06.1 workflow with a Windows/Ubuntu Python 3.11 quality matrix and a six-cell Playwright matrix. It does not configure a Git remote, run hosted CI, change production behavior, or start Phase 06.3. The project remains on `main` with no remote. NET-08 remains PARTIAL and the Phase 05 residual risks remain open.

The actual starting point was the accepted commit `private-development-checkpoint`. The working tree was clean, the repository had 31 commits and 128 tracked files, and no remote was configured. Python is CPython 3.11.0 in the independent project's `.venv`. The protected original contains 2,294 directory/file records (2,020 files and 274 directories). Before work, a complete inventory digest over sorted record kind, relative path, byte length, UTC modification ticks and per-file SHA-256 was `7ad0987c005b0bb419f5a4e8a77897c4bde8649a7ec59775ef140eecda7e99e0`. The expected `app.py` and `protected reference script` SHA-256 values matched. The independent root and Python executable resolve outside the original project. No workspace junction or symbolic link is used for the project root.

The system has no installed WSL distribution, and no other authorized Linux runtime was found. Linux jobs are implemented and statically checked, but Linux execution is NOT RUN. This is not a Linux compatibility result.

## CI architecture

The existing `.github/workflows/ci.yml` now has two independently gated jobs:

| Job | Matrix | Timeout | Behavior |
|---|---|---:|---|
| `quality` | `windows-2025`, `ubuntu-24.04`; Python 3.11 | 35 min | Exact lock install, editable install, lock comparison, `pip check`, Ruff lint/format, strict mypy, non-browser regression, branch-aware total and per-module coverage, sdist/wheel, offline CLI checks |
| `browser` | Both OS labels × Chromium, Firefox, WebKit | 30 min | Exact lock install, selected Playwright browser install, all 13 existing production dashboard cases, JUnit, screenshots and failure traces |

Both matrices set `fail-fast: false`, so a failure on one platform or engine does not cancel sibling jobs or their evidence. Each quality job independently applies the 90% branch-aware overall threshold and the 90% threshold for every production module. The non-browser selection excludes browser, performance, stress and soak markers. The selected runners are explicit labels rather than floating `*-latest` aliases. GitHub documents both labels as hosted runner labels; the runner image itself receives ongoing updates and can be retired under GitHub's image lifecycle. Ubuntu 24.04 is an LTS release; its OS lifecycle and GitHub runner image lifecycle are separate and must both be reviewed. See [GitHub runner labels](https://docs.github.com/en/actions/how-tos/write-workflows/choose-where-workflows-run/choose-the-runner-for-a-job) and [runner image lifecycle](https://github.com/actions/runner-images#image-lifecycle).

The workflow uses Bash for portable multi-line install and test commands. On Windows hosted runners, Git for Windows provides Bash. The project install remains `pip install --requirement requirements-dev.lock` followed by editable `--no-deps --no-build-isolation`. The browser jobs verify the installed lock and `pip check` before test execution.

## Dependency and browser provenance

The existing 62-line lock contains exact `name==version` pins without environment markers. It includes Playwright 1.66.1, pytest-playwright 0.10.0, pytest-base-url 2.1.0, and `librt==0.17.0` (a mypy runtime dependency). The pinned librt release publishes CPython 3.11 Windows x64 and Linux manylinux x64 wheels; its wheel platform varies while its pinned package version does not. The remaining packages are pinned identically on both matrix platforms. The exact lock-to-installed-distributions comparison remains enabled; there is no platform-specific omission list or weakened comparison. [PyPI's librt release files](https://pypi.org/project/librt/0.17.0/) show the Windows and manylinux CPython 3.11 builds.

Playwright Python 1.66.1 expects its matching browser revisions: Chromium 161.0.8219.4, Firefox 162.0.1 and WebKit 27.2. CI installs only the selected engine through `python -m playwright install <engine>`. Ubuntu also runs the official `python -m playwright install-deps <engine>` mechanism for that engine's OS libraries. Playwright documents that its browser revisions are paired to the installed Playwright release and provides the OS dependency install command in its [browser installation documentation](https://playwright.dev/python/docs/browsers).

The existing axe-core 4.14.1 asset remains under `tests/browser/assets/`, with the Phase 05.3 verified npm package SHA-512 SRI recorded there. It is loaded only by browser tests from the local file system. Production HTML has no axe script, CDN, external font, or other external asset. Python `pip-audit` results do not audit Playwright browser executables or the JavaScript axe-core asset.

For this local Windows run, matching browser binaries were already installed under the local Playwright cache and registered for Playwright 1.66.1. That existing cache was only read. The first attempt to create a new project-local browser cache was denied by the managed sandbox and was stopped; no browser was installed globally by this phase. The workflow's fresh hosted jobs use Playwright's official downloads.

## Browser coverage and isolation

Each browser matrix cell selects `tests/browser` with `-m browser`; the collected inventory remains 13 unique browser cases per engine. The tests generate reports through the production renderers, navigate local `file://` reports, use the existing Page Object Model, exercise accessibility and hostile input, check print media, and test the required 1440×900, 768×1024, 390×844, and 320×700 viewports. Request routing records and aborts HTTP(S) requests. No live monitoring target, Slack endpoint, public receiver, or public listener is used. Installation traffic happens before test execution.

On Windows, Chromium, Firefox, and WebKit each passed 13/13. Browser versions reported by Playwright were respectively 161.0.8219.4, 162.0.1, and 27.2. Tests observed zero external HTTP(S) attempts, console errors, page exceptions, or failed resources. The tests generated viewport screenshots for all four viewport cases per engine and a Chromium print preview. These are actual local Windows results; they do not represent the unrun Ubuntu cells. Playwright WebKit is not native Safari testing.

## Cross-platform compatibility review

The existing project and tests use `pathlib` for report paths and generated file URIs, UTF-8 for report reads/writes and subprocess output, argument arrays rather than shell-form subprocess commands, and explicit process exit-code checks. Browser fixtures use pytest temporary directories for generated HTML and JSON. CI report paths use forward slashes, which Python and Bash accept on the selected runners. Screenshots, traces, JUnit, coverage and build outputs remain inside ignored project `reports/` and `dist/` folders.

The local Windows non-browser and browser suites cover synthetic TLS certificate generation/trust, loopback-only sockets, cleanup, subprocess/exit-code handling, file replacement and CLI paths. Windows regression and all three local browser suites passed. Static review did not identify a reproducible production defect requiring a source change. No test established Linux path, permission, resolver, signal or socket behavior. Such behavior must be confirmed on the actual Ubuntu runner; no defect is marked fixed based only on static review.

## CI artifacts and security

Quality artifacts use `ci-quality-windows-py311` and `ci-quality-ubuntu-py311`. Browser artifacts use `ci-browser-<os>-<engine>-py311`, for example `ci-browser-ubuntu-webkit-py311`. JUnit names also include OS and browser. Artifact uploads run with `always()` to retain evidence, use 14-day retention, and do not change a failed test/job result. Quality artifacts contain JUnit, coverage XML/JSON, the evidence-derived gate summary, wheel and sdist. Browser artifacts contain JUnit, synthetic dashboard viewport screenshots, and failure screenshots/traces. No certificates, private keys, credentials, virtual environments, or machine inventory are collected.

Both jobs retain only `contents: read`. Checkout disables credential persistence. Existing official actions remain pinned to immutable full commit SHAs: checkout v7.0.1 (`3d3c42e5aac5ba805825da76410c181273ba90b1`), setup-python v7.1.0 (`6d4fd22b20465ccc0f7354476588e8df7c9ca0e0`) and upload-artifact v7.0.2 (`cf430e030ddbb5b0abf93d22962f4752f3646cd9`). No action was added. Job timeouts are bounded and no `continue-on-error`, `pull_request_target`, credentials, or untrusted event text in shell commands is used. Pip caching remains separated by OS/Python through setup-python and keyed by `requirements-dev.lock`; browser downloads are not cached across engines.

## Local commands and results

The workflow-equivalent Python regression and quality checks remain the Phase 06.1 commands documented in [the CI foundation record](phase06-01-ci-foundation.md). The browser commands used locally were:

```powershell
# Use the installed Playwright browser cache or set PLAYWRIGHT_BROWSERS_PATH locally.
python -m pytest -q -o junit_family=legacy -m browser tests/browser --browser chromium `
  --screenshot only-on-failure --tracing retain-on-failure `
  --output reports/browser/failure-artifacts --junitxml reports/browser/windows-chromium-junit.xml
```

Repeat the command with `firefox` and `webkit`, changing the engine and JUnit filename. Local engine results were Chromium **13 passed in 11.44 s**, Firefox **13 passed in 26.92 s**, WebKit **13 passed in 15.05 s**. There were zero failed, skipped, or deselected cases in each invocation. This is 39 executed test instances, but still 13 unique browser test cases.

The final local Windows non-browser regression passed **365**, with 0 failures/errors/skips and 32 deselected, in 32.44 s. Its branch-aware coverage was **95.62%**, and all 28 production modules met 90%; per-module values match the table in the [Phase 06.1 report](phase06-01-ci-foundation.md). The full default regression passed **378**, with 0 failures/errors/skips and 19 opt-in cases deselected, in 38.21 s. The 25 quality-gate unit tests passed separately in 0.31 s. The full default includes 13 Chromium cases. The 397 collected unique cases comprise 365 non-browser regression, 13 browser, 18 opt-in performance/stress, and one opt-in soak case. The performance/stress and soak tests were not rerun because no production behavior changed; they remain separate opt-in profiles. This phase reran all browser cases per engine; it did not combine coverage across engines or OSes.

Other Windows results: editable install PASS; exact dependency lock 62/62 and `pip check` PASS; Ruff check PASS; Ruff format PASS with 106 files already formatted; strict mypy PASS over 28 source modules. `python -m build --sdist --wheel --no-isolation` built `secure_sitemap_monitor-0.1.0.dev0.tar.gz` and `secure_sitemap_monitor-0.1.0.dev0-py3-none-any.whl`. `tools.quality_gate cli-smoke` passed help, version, `config/example.toml` validation, and the offline demonstration (the expected synthetic unhealthy demo exit code is checked by the gate). PyPI and OSV `pip-audit` each reported zero known vulnerabilities; the PyPI audit covered 62 third-party distributions and skipped the unpublished local editable project, while OSV covered 63 entries including it. These results do not audit browser binaries or axe-core.

## Workflow validation and hosted-run status

Local validation uses YAML parsing plus verified actionlint v1.7.12 (the same official binary and checksum validation recorded in Phase 06.1). Matrix expansion is two quality cells and six browser cells. Action references are unchanged from the previously verified official full-SHA pins. Browser artifact names and JUnit paths include both matrix dimensions, while quality artifacts include the OS and Python version. Permissions remain read-only, timeouts are bounded, and matrix failure cancellation is disabled. Static validation does not prove that GitHub schedules the selected images or that their commands pass.

GitHub-hosted workflow execution is **NOT RUN**. Linux regression and all three Linux browser cells are therefore **NOT RUN**. On the first authorized hosted run, inspect actual runner image and Python versions; confirm exact lock comparison and `pip check` on Ubuntu; inspect each OS's total and all-module branch coverage; verify the 2 quality and 6 browser jobs finish independently; confirm 13 browser cases and browser version per cell; check zero external requests and no console/page errors; retrieve each uniquely named artifact; and verify screenshots, JUnit, summaries and failure traces have the expected contents. Do not report Linux compatibility until those jobs pass.

## Findings and remaining limitations

No new compatibility defect was reproduced, so no defect identifier or production fix was added. The CI configuration is implemented, Windows verification is complete, and cross-platform verification is partial because the local machine has no Linux runtime and hosted workflows were intentionally not run. RR-003 should be updated from “matrix not configured” to “matrix configured; platform and parallel execution evidence pending.” NET-08 remains PARTIAL. Process RSS/handle profiling, DNS resolver cancellation limits, physical mobile devices, native Safari, manual screen-reader testing, production behavior, public release rights, and all other residual risks remain as documented.

Phase 06.3 remains out of scope. It may add the separately reviewed dependency/security automation workflow; it must account for the audit boundary around browser binaries and the test-only JavaScript asset.
