# Phase 06.4 performance workflows

> Historical verification used the development naming. Commands and module paths are adapted to this publication candidate.

## Execution

The manually dispatched `performance.yml` workflow runs on Windows 2025 with Python 3.11. Select `performance-stress`, `soak` or `all`. The default is `performance-stress`. The input is passed through an environment variable and checked against the Python command's fixed choices. Pushes and pull requests use the ordinary CI workflow. Linux performance execution remains a possible extension after verification.

The job has a 30-minute timeout. The performance and stress process has a 600-second limit and the soak process has a 420-second limit. The `all` profile runs them sequentially. The soak fixes the workload at 300 seconds, with one signed local request every 0.5 seconds. Its existing worker and queue bounds remain in force. The wrapper terminates the process tree on Windows if the process exceeds its limit or is interrupted.

The existing `performance or stress` selection in `tests/performance` contains 18 cases. It covers XML size and nesting, monitoring concurrency and budgets, report rendering, Slack queue and replay pressure, and DNS saturation and recovery. The `soak` selection contains one case. The test fixtures use loopback listeners, synthetic credentials and TLS, and a network guard. No public target is needed.

```powershell
python -m tools.performance_gate --profile performance-stress
python -m tools.performance_gate --profile soak
python -m tools.performance_gate --profile all
```

The last command runs both profiles. Each profile writes `junit.xml`, `benchmark.json`, `gate.json` and `summary.md` under `reports/performance/<profile>/`. The wrapper removes prior evidence for that profile before starting. It verifies the exact selected test names, rejects failures and skips, and checks required measurements and their basic types. Missing or invalid evidence, a nonzero exit, interruption or timeout fails the gate. The soak evidence must account for all 600 requests, jobs and callbacks with an empty queue after drain.

The workflow uploads only the named evidence files for 14 days, using the profile, platform, run ID and attempt in the artifact name. It uses read-only contents permission, pinned actions, and checkout without persisted credentials. No test certificates or private keys are collected. Benchmark timings describe the runner and synthetic workload. Existing test assertions remain in force, including bounded resource and latency checks. Process RSS and handle measurements may be unavailable. A successful soak cannot establish freedom from memory leaks.

## Verification

Local execution and measurements are recorded in the [final CI report](phase06-final-ci-report.md). The first performance run exposed stale date fixtures. The monitoring and DNS tests now generate current UTC timestamps. The parser fixture retains its fixed date because it checks parsing rather than freshness. This changes test data only. See the defect register in the final report.
