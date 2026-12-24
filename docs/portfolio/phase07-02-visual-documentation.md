# Phase 07.2 visual documentation

> Historical verification used the development naming. Commands and module paths are adapted to this publication candidate.

## Executive summary

The README now links to a curated dashboard preview and the [visual overview](visual-overview.md). Six screenshots, three SVG charts and six Mermaid diagrams document the implementation and local evidence. The [asset manifest](asset-manifest.md) records provenance and regeneration steps. The recommendation is **CONDITIONAL GO** for Phase 07.3 after explicit owner approval.

## Baseline

The independent repository started at `private-development-checkpoint` on `main`, with 36 commits, 140 tracked files, a clean tree and no remote. The protected original matched its canonical inventory and source hashes.

## Visual strategy and inventory

The desktop, tablet, mobile and narrow captures use the production HTML renderer and deterministic offline demo data. Chromium captured the initial viewport at 1440 × 900, 768 × 1024, 390 × 844 and 320 × 700. All six committed screenshots were opened and reviewed for layout and visible private information. The responsive test checks document overflow and access to the final table column. Images contain no browser chrome.

The application, monitoring, Slack, CI/CD, test and security diagrams are maintained as Mermaid source in the overview. All six parsed with Mermaid 11.17.2 and rendered in local Chromium. The diagrams distinguish configured workflows from verified local commands. GitHub rendering remains unverified.

## Defect evidence

HTML-03-D1 uses a fresh isolated replay of the retained synthetic pre-fix HTML. At 320 × 700, document width measured 8,169 px before the documented wrapping rule and 320 px after it. The two replay screenshots show the diagnostic section. The historical PNG pair was byte-identical, so it was excluded as comparative evidence. Production behavior was unchanged.

HTML-04-D1 originally measured 1.71:1 for the failed badge against the dark hero. The corrected white text and border are covered by the [browser report](../qa/phase05-03-playwright-dashboard.md) and automated axe and semantic tests. The historical report records zero violations and zero incomplete items across the three engines after correction. No distinct original contrast screenshot was retained. Automated checks do not establish complete WCAG compliance.

## Charts and provenance

The inventory chart uses fresh collection of 399 non-browser, 13 browser, 18 performance/stress and one soak case. Repeated browser runs do not add unique cases. The coverage chart uses the fresh branch-aware JSON and marks the 90% threshold for every module.

The soak graphic uses the Phase 06.4 local benchmark. The 18-case performance/stress profile took 47.87 seconds. The five-minute synthetic soak completed 600 signed requests, 600 jobs and 600 local HTTPS callbacks, with ACK p95 of 38.00 ms and zero queue depth after drain. The workload was not rerun in this phase. These observations do not establish a production SLA or capacity. Process RSS and handle profiling were unavailable.

The manifest lists each asset, source, scope, review status and regeneration procedure. Raw traces, tool dependencies and benchmark files remain ignored.

## Confidentiality and publication

The new screenshots and charts were visually reviewed. The new documentation uses portable paths and synthetic data. The publication audit handover identifies six historical reports with personal paths in both current and earlier revisions. All six block publication pending owner review. Gitleaks cannot establish absence of proprietary information. Historical evidence and Git history were preserved.

## Regression and quality

| Check | Result |
| --- | --- |
| Default regression | 412 passed, 19 deselected |
| Non-browser regression | 399 passed, 32 deselected |
| Chromium, Firefox, WebKit | 13 passed per engine on Windows |
| Branch-aware coverage | 95.62%, all 28 production modules at least 90% |
| Ruff lint and format | PASS |
| Strict mypy | PASS, 28 source files |
| Package builds | PASS, sdist and wheel |
| Lock and pip check | PASS, 86 exact third-party packages |
| PyPI and OSV | PASS, zero known vulnerabilities across 86 locked packages |
| Workflow validation | PASS, actionlint 1.7.12 |
| Offline CLI | Help, version and validation passed; demo returned expected exit 1 |

PyPI skipped the unpublished editable project and OSV included it. Browser binaries and test-only JavaScript remain outside Python advisory coverage. The previous Bandit checkpoint had zero gated findings and ten reviewed low findings. The validated SBOM contained 87 components.

## Security scans and integrity

Gitleaks 8.30.0 was verified against the recorded executable checksum. The intended file snapshot and exact staged content are scanned before commit. The complete history and exact committed archive are scanned after commit. Final scan outcomes and commit identity are supplied in the owner handoff.

The canonical original inventory remained at 2,294 records with the same digest and source hashes. No artifacts were created inside the original. Production code and existing tests and workflows were unchanged.

## Files and Git status

The README was updated. New files comprise six PNG screenshots, three SVG charts, the visual overview, asset manifest, publication handover, this report and two local generation/validation helpers. Generated evidence remains ignored. The final commit identifier is available with `git rev-parse HEAD` and in the owner handoff.

## Remaining limitations

NET-08 remains PARTIAL because an in-flight OS resolver call cannot be forcibly cancelled. Linux, GitHub-hosted and Dependabot execution remain NOT RUN. Native Safari, physical devices, parallel isolation and manual assistive-technology assessment remain open. No production deployment or independent penetration test was performed. Publication rights and owner risk acceptance remain unconfirmed.

## Proposed Phase 07.3

After owner approval, prepare focused QA case studies using the existing defect, traceability and risk evidence. Preserve the limits of the responsive replay and accessibility measurements. Keep publication sanitization and owner decisions for Phase 08.

**CONDITIONAL GO** for Phase 07.3 planning only. Stop here pending explicit owner approval.
