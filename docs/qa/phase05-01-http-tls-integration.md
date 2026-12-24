# Phase 05.1 HTTP and TLS integration report

> Historical verification used the development naming. Commands and module paths are adapted to this publication candidate.

Date: 2026-12-23. Project: independent `secure-sitemap-monitor`, baseline `private-development-checkpoint`.

## Scope and isolation

Phase 05.1 added loopback-only tests for the secure HTTP client and runtime URL policy. The custom server binds only `127.0.0.1` or `::1` on an OS-assigned port. A test-only injected URL policy accepts exactly the synthetic `phase051.test` name and that server's ephemeral port; its resolver permits only that server's loopback address. The tests retain production `_PinnedPool`, pinned connection, urllib3 request handling, TCP sockets, TLS handshake and hostname validation. A pytest autouse guard rejects hostname resolution and non-loopback socket connects. Production URL-policy tests still reject loopback before connecting.

`trustme` 1.2.1 creates a per-test synthetic CA and certificates. Trust is injected only into the test client context. Certificate material is loaded from temporary files and removed immediately. No Windows trust settings changed and verification remains required. Runtime used Python 3.11.0, OpenSSL 1.1.1q (5 Jul 2022), urllib3 2.8.1.

## Results

- 35 integration cases passed on each of three consecutive final executions; no failures or skips. Wall times reported by pytest were 5.00 s, 4.60 s, and 8.29 s. JUnit XML is under the machine's Temp directory, not in the repository.
- Trusted TLS succeeded for IPv4 and IPv6. The server observed `phase051.test` as SNI, the socket connected to the resolver-selected loopback IP, and the observed peer matched. Hostname mismatch, untrusted and expired certificates failed as TLS errors with one attempt and no response body. A plaintext peer failed as a permanent TLS handshake error.
- Mixed public/private resolver answers failed closed before any socket. A simulated DNS answer change after validation did not change the actual connected peer. Production loopback URL use remained rejected.
- Response checks covered below/exact/over byte boundaries, malformed and oversized Content-Length, missing Content-Length, chunked data, unsupported content encoding, malformed chunk framing, incomplete bodies and streamed overflow. Response and pool cleanup ran on error paths.
- Relative redirects, loops, maximum redirect count, unsupported schemes, prohibited destinations, retry limits and permanent HTTP failures were exercised without external requests.
- Timing evidence from the repeatability JUnit runs included a 0.12 s configured read timeout observed at 0.125–0.14 s; 0.25 s header deadlines observed at 0.25 s; 0.24 s slow-stream deadlines observed at 0.25–0.27 s; 0.35 s retry-chain deadline observed at 0.359 s; 0.30 s redirect-chain deadline observed at 0.297–0.313 s; and 0.12 s TLS handshake timeout observed at 0.125 s.
- The external-network guard allowed no non-loopback connection. No public monitoring target, Slack endpoint, proxy, or external DNS service was contacted by integration tests.

## Defects and disposition

| ID | Requirement | Finding and correction | Status |
| --- | --- | --- | --- |
| NET-08-D1 | NET-08 | Blocking `getaddrinfo` previously ran synchronously outside timeout accounting. Added four fixed daemon resolver slots, caller-side timeout, fail-closed capacity handling and documented cancellation limits. | PARTIAL: caller is bounded and workers are capped; an in-flight OS resolver call cannot be cancelled and can occupy a slot until it returns. |
| NET-07-D1 | NET-07 | `response.read(amt)` could perform repeated underlying reads with a renewed socket timeout, letting a slow stream exceed the operation deadline. Switched to one underlying read per loop and reset the socket timeout from the remaining operation budget. | RESOLVED: loopback slow-stream tests stop within about 0.03 s of the configured deadline. |
| NET-01-D1 | NET-01 | Non-TLS peer errors could be reported as a generic interrupted response. Connection/TLS timeout and handshake failure classification now distinguishes handshake failures from post-response framing errors. | RESOLVED: non-TLS peer is classified as TLS and is not retried. |

## Regression and quality gates

- Full suite: 269 passed, 0 failed, 0 skipped. Coverage: 93.53% overall; `http_client.py` 85%; every source module at least 85%.
- Ruff lint: PASS. Ruff formatting: PASS. Strict mypy: PASS (28 source files). `pip check`: PASS.
- Wheel build: PASS with the installed build dependencies and `--no-isolation`.
- PyPI pip-audit: PASS, zero known vulnerabilities. OSV pip-audit: PASS, zero known vulnerabilities. 56 installed third-party distributions were audited; the unpublished local editable project was explicitly skipped.
- The baseline dependency lock was updated with `cffi==2.1.1`, `cryptography==51.0.1`, `pycparser==3.12`, and `trustme==1.2.1`. `trustme` is a development-only extra.
- Gitleaks scans and original-project after-inventory comparison are recorded in the final phase checkpoint. No public or production verification was performed.

## Limits and traceability

Requirement-by-requirement outcomes are in [the Phase 05 QA inventory](../phase05-qa-requirements.md). NET-08 remains PARTIAL because Python cannot interrupt a blocking OS resolver call; the daemon worker cap prevents unbounded threads, but repeated stalled calls can exhaust all four slots and cause subsequent DNS attempts to fail closed. This is not a claim of fully cancellable DNS or production DNS verification.

Phase 05.2 end-to-end sitemap monitoring is not started by this report. Browser, Slack callback, performance/stress, deployment and live-target checks remain outside this phase.
