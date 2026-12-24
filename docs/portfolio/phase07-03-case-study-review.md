# Phase 07.3 case study review

> Historical verification used the development naming. Commands and module paths are adapted to this publication candidate.

## Executive summary

The [QA engineering case study](qa-engineering-case-study.md) consolidates risk-based strategy, test architecture, defects, security and reliability decisions. The [interview guide](interview-guide.md) provides 15 evidence-based discussion prompts and portfolio wording. The recommendation is **CONDITIONAL GO** for Phase 08 planning after owner approval.

## Baseline verification

The independent repository began on `main` at `private-development-checkpoint`, with 37 commits, 155 tracked files, a clean tree and no remote. The protected original matched the canonical inventory and both source hashes.

## Case study and evidence

The case study connects the application boundaries to the [requirements matrix](../qa/requirements-traceability-matrix.md), [defect register](../qa/defect-register.md) and [risk register](../qa/residual-risk-register.md). It covers controlled TLS, browser accessibility, replay protection, DNS limits, performance and CI gates. The matrix retains 35 PASS, four PARTIAL and one NOT RUN across 40 requirements.

The responsive replay reproduced 8,169 px at a 320 px viewport before wrapping and 320 px after it. The historical PNG pair is identical. The contrast report records 1.71:1 and subsequent automated checks. No distinct original contrast image is available. The replay control uses 16 synchronized signed requests, one accepted job and an injected delivery counter. Separate tests verify actual local TLS callbacks.

NET-08 remains PARTIAL. Four synthetic resolver slots saturated and 100 further calls failed closed. Recovery was observed after controlled calls returned. The OS resolver cannot be forcibly cancelled.

## Interview and portfolio material

The guide contains 15 questions, a repository description, two-sentence portfolio description, five conditional CV bullets and short and extended walkthroughs. Personal contribution claims must be adapted to the work actually performed.

## README and consistency

The README links the case study, interview guide and [visual overview](visual-overview.md). The documentation index retains links to the final QA and CI reports. The case study distinguishes unique cases, overlapping selections and repeated browser executions. No unsupported production, affiliation or hosted-success claims were identified in the new material.

## Confidentiality

The publication handover preserves all six historical publication blockers and adds the Phase 08 checklist. The review remains PARTIAL until the owner decides how to handle historical paths and publication rights. No historical evidence or Git history was rewritten. Secret scanning cannot establish complete confidentiality.

## Regression and coverage

| Check | Result |
| --- | --- |
| Unique collection | 431 |
| Default regression | 412 passed, 19 deselected |
| Non-browser regression | 399 passed, 32 deselected |
| Branch-aware coverage | 95.62%, all 28 production modules at least 90% |
| Gate test collections | 26 quality, 21 security, 12 performance |
| Ruff lint and formatting | PASS |
| Strict mypy | PASS, 28 source files |
| Lock and pip check | PASS, 86 exact third-party distributions |
| Source distribution and wheel | PASS |
| CLI | Help, version and validation passed. Offline demo returned expected 1 |
| PyPI and OSV | PASS, zero known vulnerabilities across 86 locked packages |
| Workflow validation | actionlint 1.7.12 PASS |

Fresh logs are under ignored `reports/phase073/`. Browser results of 13 cases per engine come from Phase 07.2. Performance and soak results come from Phase 06.4 and were not rerun. The earlier report records 18 performance/stress cases in 47.87 seconds. The retained JUnit suite records 47.698 seconds and the gate wrapper 48.844 seconds, reflecting different timing boundaries. The five-minute soak completed 600 requests, jobs and local HTTPS callbacks, with ACK p95 of 38.00 ms and zero queue depth after drain. RSS and handle measurements were unavailable. These observations do not establish production capacity or an SLA.

## Security and Git scans

PyPI skipped the unpublished editable project and OSV included it. The Phase 06.4 Bandit evidence records zero gated findings and ten reviewed low findings. The validated SBOM contained 87 components. Browser binaries and test-only JavaScript are outside Python advisory coverage.

Gitleaks 8.30.0 was verified against its recorded checksum. The intended snapshot, staged changes, complete history and committed snapshot returned zero findings. The final commit identifier is supplied in the owner handoff and can be obtained with `git rev-parse HEAD`.

## Original project integrity

The opening and closing canonical inventories matched at 2,294 records and digest `7ad0987c005b0bb419f5a4e8a77897c4bde8649a7ec59775ef140eecda7e99e0`. Both source hashes were unchanged. No artifacts were created inside the original.

## Files and local checkpoint

The README and publication handover changed. The case study, interview guide and this review were added. Production code, tests and workflows remain unchanged. The local checkpoint contains 38 commits and 158 tracked files, with a clean tree and no remote. Generated artifacts remain ignored.

## Remaining limitations

Linux, GitHub-hosted and Dependabot execution remain NOT RUN. Native Safari, physical devices, manual accessibility and parallel isolation remain unverified. NET-08 is PARTIAL. Publication rights and owner residual-risk acceptance remain unconfirmed. No release, deployment or external publication occurred.

## Phase 08 readiness

The publication checklist covers the six historical blockers, full-history review, ownership, naming, licensing, residual risks, safe file inventory, hosted and Linux verification, Dependabot, versioning and release evidence. All decisions remain pending owner approval.

## Completion checkpoint

| Item | Result |
| --- | --- |
| Case study, interview guide, CV and portfolio wording | YES |
| Numerical, defect, security and performance evidence reviewed | YES |
| README and consistency review | YES |
| Broken links and image references in updated material | 0 |
| Unsupported claims identified in final new material | 0, timing boundaries clarified |
| Confidentiality review | PARTIAL |
| Six historical blockers preserved and handover updated | YES |
| Production code changed | NO |
| Original hashes and inventory unchanged | YES |
| Artifacts created inside original | NO |
| NET-08 | PARTIAL |
| Working tree clean, remote configured | YES, NO |
| GitHub modified | NO |
| Linux and GitHub-hosted execution | NOT RUN |
| Publication rights and owner risk acceptance confirmed | NO, NO |
| Phase 07.3 and Phase 07 documentation | COMPLETE |
| Phase 08 recommendation | CONDITIONAL GO |

**CONDITIONAL GO** permits planning only after explicit owner approval. Phase 08 and publication remain unauthorized.
