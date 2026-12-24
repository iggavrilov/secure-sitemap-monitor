# Phase 05.6 Test Execution Summary

> Historical verification used the development naming. Commands and module paths are adapted to this publication candidate.

## Collection and counting rules

Command: `.\.venv\Scripts\python.exe -m pytest --collect-only -q`.

The project has **372 unique collected parameterized test cases**: 353 default cases and 19 opt-in performance/stress/soak cases deselected by default. The default JUnit run contains 252 unit, 65 integration, 23 E2E, and 13 Chromium browser cases (353 total). Browser tests are a subset of the default collection; the explicit Firefox/WebKit runs are repeated executions of those same 13 browser cases, not new unique tests.

| Final Phase 05.6 execution | Command/profile | Test cases executed | Passed | Failed | Skipped | Duration |
|---|---|---:|---:|---:|---:|---:|
| Final default regression | `pytest -q -o junit_family=legacy --cov=secure_sitemap_monitor --cov-branch ...` | 353 | 353 | 0 | 0 | 39.94 s |
| Chromium browser matrix | `pytest -q tests/browser --browser chromium -o junit_family=legacy ...` | 13 | 13 | 0 | 0 | 6.24 s |
| Firefox browser matrix | same, `--browser firefox` | 13 | 13 | 0 | 0 | 25.61 s |
| WebKit browser matrix | same, `--browser webkit` | 13 | 13 | 0 | 0 | 11.83 s |
| Performance/stress | `pytest -q -m "performance or stress" -o junit_family=legacy ...` | 18 | 18 | 0 | 0 | 43.26 s |
| Soak | `pytest -q -m soak -o junit_family=legacy ...` | 1 | 1 | 0 | 0 | 300.87 s |

The six final rows comprise 411 test executions: 353 default + 13 Chromium repeat + 13 Firefox + 13 WebKit + 18 performance/stress + 1 soak. An earlier default verification run in this phase also passed 353 cases but emitted 22 JUnit-family property warnings; the final default evidence run used legacy JUnit properties and passed with no warnings. Including that preliminary invocation gives 764 total execution instances, while the unique collected inventory remains 372.

Phase 05.5 repeatability evidence is separate: the same 18 performance/stress cases passed three times (61.73 s, 63.14 s, 52.71 s) and one five-minute soak passed (302.26 s). Phase 05.6 then ran one final 18-case profile and one final five-minute soak.

## Browser matrix

| Engine | Reported version | Cases | Responsive viewports | Accessibility/security/print | Result |
|---|---|---:|---|---|---|
| Chromium | 161.0.8219.4 | 13/13 | 1440 × 900; 768 × 1024; 390 × 844; 320 × 700 | axe/semantic checks, injection and external-request guards, print media | PASS |
| Firefox | 162.0.1 | 13/13 | same four viewports | same suite | PASS |
| WebKit | 27.2 | 13/13 | same four viewports | same suite | PASS |

All final browser JUnit files report zero failures, errors, or skips. axe reported zero violations and zero incomplete items in the prior Phase 05.3 full matrix; Phase 05.6 repeated the accessibility tests in all three engines. Automated axe checks do not establish complete WCAG conformance. No manual assistive-technology test or physical-device test was run. WebKit is not native Safari.

## Performance and soak evidence

The final performance/stress JUnit has 18 passed cases. The profile JSON is `reports/performance/phase056-final-profile.json`. Final XML input sizes were 7,217 / 72,616 / 735,519 / 3,716,286 bytes for 100 / 1,000 / 10,000 / 50,000 entries. Traced peaks were 111,183 / 697,865 / 5,876,946 / 28,839,867 bytes. The 50,000-entry median parse sample was 9.422 s in the final run. Local monitor handler peaks matched configured concurrency 1 / 2 / 4 / 8; the measured request rates are synthetic local observations and not deployment promises.

The final soak profile is `reports/performance/phase056-soak.json`: 300.87 s test duration, 600 accepted signed requests, 600 completed jobs, 600 callbacks, 12 deliberately injected monitor exceptions converted to safe callbacks, queue depth zero after drain, and two of two workers alive before clean shutdown. Its process RSS and handle fields are unavailable. Traced memory and thread/queue observations are not a proof of leak-free or long-term production behavior.

## Machine-readable evidence

| Evidence | Path |
|---|---|
| Collection output | `reports/qa/phase056-collection.txt` |
| Default JUnit | `reports/qa/phase056-default.xml` |
| Branch-aware coverage XML/JSON | `reports/qa/phase056-coverage.xml`; `reports/qa/phase056-coverage.json` |
| Per-engine JUnit | `reports/qa/phase056-browser-chromium.xml`; `phase056-browser-firefox.xml`; `phase056-browser-webkit.xml` |
| Performance/stress JUnit and metrics | `reports/qa/phase056-performance-stress.xml`; `reports/performance/phase056-final-profile.json` |
| Soak JUnit and metrics | `reports/qa/phase056-soak.xml`; `reports/performance/phase056-soak.json` |
| Secret scans | Gitleaks intended files, staged content, Git history, and committed tracked snapshot: `reports/qa/gitleaks-intended.json`, `gitleaks-staged.json`, `gitleaks-history.json`, `gitleaks-tracked.json` (all zero findings) |

All these generated files are under ignored `reports/` directories and are not committed.

Phase 06.1 adds its own local CI-equivalent results and gate artifacts; see [the CI foundation report](../ci/phase06-01-ci-foundation.md). Those results include new quality-gate tests and do not change the historical Phase 05.6 counts above.
