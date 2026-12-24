# Phase 05.5 Performance, Reliability, Stress Testing and DNS Resilience

> Historical verification used the development naming. Commands and module paths are adapted to this publication candidate.

Date: 2026-12-23. Independent project: `.`. Accepted baseline: `private-development-checkpoint` on `main`.

## Scope and pre-registered acceptance criteria

This phase measures bounded, synthetic local workloads and investigates the existing four-slot DNS resolver. No test contacts a public host or service. Long profiles are opt-in pytest markers and are excluded from ordinary `pytest` runs. The standard performance/stress profile is limited to one test invocation; it will be repeated three times. One soak run is limited to five minutes. No load is generated against public Slack or monitoring targets.

Acceptance criteria were recorded before benchmark execution:

| Area | Workload and hard acceptance | Measurement / interpretation |
|---|---|---|
| XML scalability | Parse 100, 1,000, 10,000 and 50,000 generated URL entries, only when the generated document is within the existing 5,000,000-byte bound. Exact entry count and independently expected timestamp classes must match. A document over byte or entry cap must be rejected. | One warm-up and three measured samples per size; `perf_counter_ns`, entries/s and `tracemalloc` peak. A 256 MiB traced peak cap applies to the 50,000-entry synthetic input. Durations and throughput are observations, not production promises. |
| Monitor concurrency | Run the production monitor over local TLS with configured worker counts 1, 2, 4 and 8. Server-side peak handlers must never exceed the configured global/per-host limit. A run with a request budget of four must observe at most four requests and must not report healthy. | Server counters and request paths are authoritative. Report elapsed time and completed request count; no universal throughput threshold is imposed. |
| Bounds and recovery | Depth, sitemap count, bytes, URL entry count, request budget and pending queue must fail closed at their existing limits. No configured production limit is increased to make a workload pass. | Assert exact status/diagnostic and independently count local requests. |
| Resolver saturation | Four stalled synthetic resolver calls may occupy exactly four daemon slots. The caller deadline is 50 ms with a predeclared 150 ms upper tolerance. Additional callers must fail closed within 100 ms without creating resolver workers or a pending resolver queue. Each slot must be reusable within one second after its synthetic resolver returns. A later lookup must use a fresh answer. | Barriers/events control the stalls; thread names, caller elapsed time, outcomes and post-release network success are recorded. This models resolver stalls and is not a test of real OS DNS behavior. |
| Slack queue/load | Twenty-four unique signed requests use two workers and four queue slots. Accepted jobs must be at most workers plus queue capacity (six); rejected jobs must not execute. Duplicate bursts must produce one callback per accepted fingerprint. Acknowledgment remains below three seconds. | WSGI and callback receivers count requests; queue depth and active jobs are observed directly. Percentiles use nearest-rank over at least 20 measured request samples and are labelled local observations. |
| Reports | Render 10- and 500-target reports through production JSON, HTML and console renderers. Output parses/renders, counts match inputs, escaped text remains inert, and HTML diagnostic capping remains in force. | Three samples after one warm-up; `perf_counter_ns`, output bytes and traced peak. No universal throughput target. |
| Soak | Five minutes, paced to at most two synthetic cycles per second, with actual loopback WSGI requests and HTTPS callbacks. | Record completed/rejected cycles, callback count, latency distribution, thread/handle/RSS/traced-memory samples, queue depth, and recovery. Any uncaught exception, duplicate callback, unbounded queue, leaked worker, or failure to complete accepted work is a failure. RSS and allocator retention are reported; growth alone is not labelled a leak without repeated comparable-window evidence. |

These criteria will not be relaxed in response to observed results. Workloads, Python/dependency versions, process configuration, warm-ups, sample counts and variability will accompany measurements.

## Environment and implementation

Measured on Windows 10 build 10.0.26300, CPython 3.11.0, OpenSSL 1.1.1q, eight logical CPUs, and 31.86 GiB physical memory (14.12 GiB available at the baseline check). The working tree started at commit `private-development-checkpoint`. Test certificates are temporary `trustme` artifacts. HTTP and HTTPS test servers bind only to loopback and ephemeral ports; an autouse guard rejects hostname DNS and non-loopback socket connections in the performance directory.

The opt-in profile measures the production XML parser, monitoring executor and report serializers; Slack runs through the actual signed Flask endpoint, bounded `BoundedJobRunner`, and pinned HTTPS delivery implementation. Resolver stalls are controlled synthetic callables. Reports are ignored under `reports/performance/`. The run-to-run spread is material for some parser and local TLS cases; these measurements describe this host and synthetic input only.

## Measurements and results

## Results

The ordinary suite collected and passed **353 tests**, with the 19 performance/stress/soak cases deselected. Coverage was 95.62%, with every production module at or above 90%. The same 18-test performance/stress profile then passed three times (61.73 s, 63.14 s, and 52.71 s). The one soak test passed in 302.26 s. Ruff, Ruff formatting, mypy, `pip check`, wheel/sdist builds, and PyPI/OSV advisory checks passed with no known vulnerabilities; the unpublished local project distribution was skipped by both advisory services. Gitleaks 8.30.0 found no matches among 115 tracked and untracked nonignored text files. Its broad scan of the full local environment reported 204 generic-key patterns, all in `.venv` third-party data and bundles; no project-source findings were present. Raw measurement JSON is available in the ignored `reports/performance/run-1.json`, `run-2.json`, `run-3.json`, and `soak.json` files.

| Workload | Observed result across repeated runs | Acceptance result |
|---|---|---|
| XML parser, 100 / 1,000 / 10,000 / 50,000 entries | Input sizes 7,217 / 72,616 / 735,519 / 3,716,286 bytes. Median sample durations across runs ranged 0.011–0.047 s / 0.126–0.642 s / 1.253–3.872 s / 11.521–13.529 s. Peak traced memory was stable per size at about 0.11 / 0.67 / 5.60 / 27.5 MiB. | Exact expected counts and timestamp classes passed; all inputs fit the 5 MB document cap; the 50,000-entry traced peak was below 256 MiB. Byte, entry, and depth stress boundaries failed closed. |
| Local TLS monitor concurrency 1 / 2 / 4 / 8 | Each run fetched 9 documents and counted 8 entries. Peak server handlers were exactly 1 / 2 / 4 / 8; every result was `FRESH`. Durations ranged 0.272–0.371 / 0.117–0.204 / 0.071–0.151 / 0.046–0.126 s. | Configured global/per-host bounds held. A four-request shared budget and queue/depth limits failed closed in stress cases. Throughput numbers are local observations, not promises. |
| 500-target report pipeline | Median render time across each three-sample run was 0.570–0.634 s; traced peak stayed near 5.46 MB. HTML escaping, JSON parsing, exact counts, and atomic output checks passed; no temporary files remained. | Passed; no universal time target was set. |
| Signed Slack queue | In each run, 6 of 24 unique requests were accepted with 2 workers and capacity 4; 18 were rejected busy. A 12-request duplicate burst yielded one accepted job. Exactly 7 callback posts followed the 7 accepted jobs. Maximum ACK was 1.050 / 0.645 / 1.021 s. | Worker and queue limits held, all callbacks matched completed accepted jobs, duplicate callbacks were zero, and ACKs stayed below 3 s. |
| DNS saturation and recovery | Four stalled synthetic resolvers occupied exactly four daemon slots; max caller time was 0.054 / 0.066 / 0.053 s. One hundred saturated calls failed closed in 0.0018 / 0.0032 / 0.0009 s without more resolver threads. After release, worker count returned to zero; a fresh answer, local HTTPS monitor (`FRESH`), and local TLS callback succeeded. | Synthetic saturation/recovery criteria passed. This does not demonstrate cancellation or bound the duration of an actual OS resolver call. |
| Five-minute soak | 600 accepted signed requests, 600 completed jobs, and 600 local HTTPS callbacks over 299.61 s. Twelve deterministic monitor exceptions were converted to safe callbacks. ACK p50/p95/max was 13.4 / 40.8 / 62.0 ms. Queue depth was zero after drain and both configured workers remained alive. | Passed. No request or callback was lost or duplicated. |

During the soak, traced Python memory grew from 152 bytes to approximately 3.29 MB at completion, while the active thread count remained five. This is consistent with replay fingerprints retained within the configured 616-entry bounded cache, plus measurement/runtime allocations; it is not evidence of an unbounded leak. The Windows RSS and process-handle sampler returned unavailable values in this runtime, so process-level growth could not be quantified. The soak therefore supports bounded queue/worker and application-level traced-memory observations, not a process-RSS leak conclusion.

## NET-08 decision

The existing option (A), four fixed daemon resolver slots with bounded caller waits and fail-closed saturation, remains the recommended design for this phase. The experiment establishes quick return and recovery when a synthetic resolver eventually returns, plus fast fail-closed behavior while all four slots are occupied. It confirms the documented availability limitation: a genuinely stuck OS `getaddrinfo` call cannot be cancelled by Python and can retain a slot indefinitely.

Option (B), moving DNS into cancellable subprocesses, would add process startup and IPC overhead and platform-specific lifecycle complexity; cancellation still would not prove the underlying OS call stopped. Option (C), replacing the system resolver with a different async/custom DNS client, changes platform resolver semantics, trust and operational dependencies and is not justified by these synthetic measurements. Neither redesign was implemented. NET-08 remains **PARTIAL**: caller waiting and worker count are bounded, but the duration of underlying OS resolution and indefinite-saturation recovery are not.

No production performance defect or justified tuning change was identified. No limits were raised. No Phase 05.6 work was started.
