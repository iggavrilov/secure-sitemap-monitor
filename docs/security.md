# Security design

The manual performance workflow uses read-only permissions, pinned actions and loopback-only synthetic workloads. It uploads named evidence files. The security workflow also scans the performance gate with Bandit. See the [final CI report](ci/phase06-final-ci-report.md).

Phase 06.3 adds a separate security workflow for history and tracked snapshot secret scans, exact Python dependency audits, Bandit and a validated CycloneDX SBOM. The workflow fails on missing evidence and uses read-only permissions. See the [security automation record](ci/phase06-03-security-automation.md) for policies, local results and scope. Browser binaries and test-only axe-core JavaScript remain outside Python advisory coverage.

The HTTP controls below were implemented in Phase 04.1 and locally integration-tested in Phase 05.1. XML, traversal, freshness, reporting, and CLI controls described here are implemented in their respective phases. The optional Slack adapter is described in the Slack controls section.

## HTTP transport controls

The synchronous transport is GET-only and uses urllib3 directly. It does not use environment proxy variables. URLs are HTTPS-only on port 443, reject credentials, fragments, Unicode/deceptive host forms, and ambiguous numeric hosts. Every DNS answer is classified; one prohibited address rejects the target. The custom HTTPS connection then dials a validated literal address, while retaining the URL hostname for TLS SNI and certificate identity. This prevents a second DNS lookup from changing the socket destination.

Automatic redirects are disabled. Relative and absolute redirects are resolved and revalidated at each hop, with a hop cap and visited-URL detection. Only identity content encoding is accepted, so compressed expansion cannot bypass the byte cap. Response bytes are streamed and counted. Connect/read timeouts, an overall deadline, and bounded transient retries are applied. Errors do not include raw URLs or headers.

Phase 05.1 verified the real socket/TLS path using a synthetic CA and an injected policy constrained to the test server's ephemeral loopback endpoint. Production policy still rejects private and loopback addresses. This establishes local transport behavior only; no live monitoring host, Slack host or production deployment was contacted.

The HTTP client's resolver now runs in one of four fixed daemon worker slots. The caller times out and fails closed if a resolution stalls, and no lookup can add work beyond those slots. Python cannot cancel a blocking OS `getaddrinfo` call: a worker may remain occupied until the call returns. If all four are occupied, new resolutions fail closed. NET-08 is therefore partial, not fully passed. The owner accepts this risk for demonstration and portfolio use only. Production deployment is not authorized. Monitoring concurrency and request budgets are covered by the engine described below, but deployment-level capacity and egress controls remain operational concerns.

Phase 05.5 saturated all four slots using synthetic blocking resolvers and observed 100 further lookups fail closed without extra threads. Releasing the test resolvers restored all slots, and a later local HTTPS monitor and callback succeeded. This validates bounded behavior and recovery after return only; it does not establish cancellation or an upper bound for a stuck OS call. The existing four-slot design remains in place and NET-08 stays partial. See the [Phase 05.5 report](qa/phase05-05-performance-reliability.md).

Phase 05.2 runs the production monitor and reporting pipeline over local TLS responses with only the synthetic resolver, exact loopback test policy and CA trust injected. Tests cover cross-origin denial, shared retry/redirect/request budgets, per-host concurrency, malformed and oversized sitemap responses, TLS failure, partial reports, diagnostic redaction and report overwrite behavior. A global network guard rejects any connection outside loopback. No test verifies a public host or production DNS.

Phase 05.3 opens only locally generated `file://` reports. Browser contexts record page-originated HTTP and HTTPS attempts and abort each before network access. The tests assert no external attempts, unexpected navigation, dialogs, injected DOM, browser console errors, page exceptions, or failed required resources across Chromium, Firefox and WebKit. The report receives synthetic hostile strings and a sensitive query canary; escaping and report-model redaction keep the values inert and the query secret absent. axe-core is test-only and is not embedded in production HTML. This is browser request interception, not a claim of operating-system network isolation.

Phase 04.2 adds defused XML parsing with DTD/entities/external references prohibited, bounded byte, 32-level XML nesting, and entry counts, iterative traversal with depth/count/request/queue/aggregate limits, and explicit same-origin defaults. Freshness compares each page entry, not index metadata. Date-only lastmod is represented as UTC midnight with `date` precision; timezone-naive date-times are invalid. Timezone-aware values are normalized to UTC. Values over five minutes ahead of the injected clock are classified as future. Missing/invalid/future values prevent a fully healthy target status.

| Finding | Planned control | Planned regression evidence |
|---|---|---|
| F-01 | Verify Slack signature over raw body, timestamp, constant-time comparison | Invalid/missing/stale signature rejected |
| F-02 | HTTPS-only targets, public DNS answer checks, literal-IP connection pinning, and per-hop redirect validation | Untrusted host/scheme, unsafe DNS answers and redirects rejected |
| F-03 | Bounded workers, queue and rate limit | Capacity boundaries hold under concurrent requests |
| F-04 | Validate sitemap roots, timestamps and bounded traversal | Malformed XML, cycles and boundaries return structured failures |
| F-05 | Classified exceptions and safe structured logs | Error classes visible without sensitive values |
| F-06 | Production WSGI deployment guidance; optional web adapter | Production instructions do not use development server |
| F-07 | Pinned HTTPS transport, timeout, byte and redirect limits | Unsafe destinations and oversized/slow responses stop safely |
| F-08 | Structured redacted logging | Secret and callback values absent from captured logs |

Threats also include replay, DNS rebinding, entity expansion, dependency vulnerabilities, repository secret leakage, and excessive CI permissions. Future controls and tests are detailed in the QA strategy and must be reviewed before release.

## Optional Slack adapter

The optional Flask adapter verifies the Slack signature against the unmodified request bytes, checks a bounded timestamp window and constant-time HMAC, then validates required workspace/user and optional channel allowlists. It accepts only a small command grammar over configured target identifiers. Replay fingerprints are HMAC-derived and stored in a bounded process-local cache; rate state is also bounded and process-local. A fixed worker pool and bounded queue keep request handling responsive. For multi-process WSGI deployments, these local controls do not coordinate across processes.

Callback URLs are treated as bearer capabilities. Delivery accepts only the exact `hooks.slack.com` standard host, port 443 and the command path shape; credentials, query/fragment, redirects and alternate hosts are rejected. Every DNS answer must be public, and the POST connection uses a validated literal address while TLS verifies the hostname. DNS and response work have bounded concurrency, timeout, deadline and byte limits. Callback values and signing secrets are excluded from logs. GovSlack callback hosts are unsupported. See [Slack integration](slack-integration.md) for defaults and deployment guidance.

Phase 05.4 exercised this endpoint through actual loopback HTTP and the callback path through actual loopback TLS sockets. The tests inject synthetic credentials, a test CA, an exact callback resolver answer, and a local-only address validator/pool factory. Production defaults remain public-address-only and fixed to Slack's exact host and port. Signed raw-body checks, authorization, replay, rate, queue and callback failure behavior were observed locally; this does not establish real Slack or production WSGI behavior. See the [Phase 05.4 report](qa/phase05-04-slack-integration.md).

## Reporting and CLI

The CLI emits no raw transport exception text in its top-level operational error message. Engine diagnostics use stable safe messages and classified codes. Report construction removes URL query and fragment values from report text. JSON contains no credentials by design; HTML escapes dynamic text, embeds CSS only, contains no scripts or external assets, and limits rendered diagnostics. Demo output is visibly marked as synthetic. File output uses a temporary file in the destination directory and requires explicit `--force` before replacement.

## Dependency audit checkpoint

On 2026-12-23, pip-audit 2.10.1 audited the installed environment against both the PyPI advisory service and OSV. Each run checked 56 third-party distributions and reported zero known vulnerabilities. The unpublished local editable project distribution was explicitly skipped; no other dependency was skipped. This dated result is a snapshot, not a claim that future dependency versions are vulnerability-free.

For Phase 05.3, PyPI and OSV audits were rerun after installing the browser development extra; both reported no known vulnerabilities. The exact lock matched 62 installed third-party distributions, and only the unpublished editable project was skipped by pip-audit. Playwright browser binaries are separate downloaded executables and are not covered by these Python package audit results. axe-core 4.14.1 is a locally vendored, test-only script from the official npm registry. Its package tarball SHA-512 SRI was verified before extracting `axe.min.js` and the MPL-2.0 license. No JavaScript script or asset is embedded in generated reports.
