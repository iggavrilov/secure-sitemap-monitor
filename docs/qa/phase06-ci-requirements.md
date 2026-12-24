# Proposed Phase 06 CI/CD Requirements

This is a requirements note only. Phase 05.6 created no GitHub Actions workflow, configured no Git remote, and made no claim of Linux compatibility. Workflow design and implementation require Phase 06 authorization.

## Fast pull-request quality job

Run from a clean checkout using Python 3.11 initially:

```powershell
python -m pytest -q -o junit_family=legacy --cov=secure_sitemap_monitor --cov-branch --cov-fail-under=90 --cov-report=term-missing --cov-report=xml:reports/qa/coverage.xml --junitxml=reports/qa/default.xml
python -m ruff check .
python -m ruff format --check .
python -m mypy src
python -m build --sdist --wheel --no-isolation
python -m pip check
```

The coverage job must also inspect coverage JSON and fail if any production module is below 90%; the configured total branch-aware floor alone does not enforce the per-module floor. Keep performance and soak tests excluded from this fast job.

## Dependency and secret checks

- Use the pinned `requirements-dev.lock`; fail if installed versions do not match all lock pins.
- Run `python -m pip_audit -s pypi --progress-spinner off` and `python -m pip_audit -s osv --progress-spinner off`. Preserve normal TLS verification and record skipped distributions.
- Verify Gitleaks v8.30.0 (or an explicitly reviewed newer version) provenance and checksum before executing it. Scan intended files, exact staged content, complete Git history, and an exact tracked-file snapshot. Redact findings in CI logs.
- Do not treat Python dependency audits as browser-binary or axe-core JavaScript audits. Retain the documented Playwright version, official browser installation flow, local axe source/license, and published SRI verification.

## Browser job

- Install the optional `browser` extra and install matching Playwright engines using `python -m playwright install chromium firefox webkit` (include operating-system browser libraries on Linux).
- Execute `pytest -q tests/browser --browser chromium`, then Firefox and WebKit, with JUnit output per engine.
- Preserve the tested viewports: 1440 × 900, 768 × 1024, 390 × 844, and 320 × 700. Collect screenshots and JUnit only where useful; do not upload large traces on every passing run.
- Run browser tests on Windows and a proposed Ubuntu job only after that runner is implemented and passes. Playwright WebKit is not native Safari; viewport emulation is not physical-device testing.

## Expensive profiles and local infrastructure

- Keep `pytest -q -m "performance or stress"` separate from the fast PR gate. Schedule it on a controlled runner or run manually; do not send load to public targets.
- Keep `pytest -q -m soak` as a separately approved/manual or scheduled bounded job. It takes about five minutes before runner overhead and should not block ordinary PR feedback.
- HTTP/TLS and Slack integration require ephemeral loopback listeners, synthetic CA certificates, fixed local resolver injection, and the external-network guard. Do not expose listeners or use live targets/Slack.
- Collection and execution should report opt-in markers as deselected in the default command.

## Artifact collection and permissions

- Upload JUnit XML, coverage XML/JSON, relevant concise logs, and failure-only browser artifacts even when tests fail. Keep raw large traces and screenshots opt-in or short-retention.
- Start workflow permissions at `contents: read`; grant job-specific write permissions only when a separately authorized release workflow needs them. Avoid repository write tokens in test jobs. Do not add deployment or publication to Phase 06 quality jobs.
- Cache pip downloads keyed by OS, Python version, and `requirements-dev.lock`. Do not cache credentials, signing secrets, or mutable test reports. Browser binaries may use Playwright’s supported cache, keyed by Playwright version and OS.
- Use concurrency cancellation for superseded PR runs where safe, but never terminate a required final soak silently; record cancellation as blocked/not run.

## Compatibility boundary

The current verified environment is Windows 10 and CPython 3.11.0. Phase 06 should propose a Windows/Ubuntu and supported-Python matrix, then report actual results. Until those jobs pass, do not claim Linux, macOS, or cross-version support.
