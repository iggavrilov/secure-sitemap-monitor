# Visual overview

The independent sitemap monitor turns bounded, validated sitemap retrieval into typed health reports. All dashboard images below use synthetic local data. Diagrams describe the current implementation and configured workflows.

## Dashboard

![Desktop synthetic sitemap dashboard](../assets/screenshots/chromium-desktop.png)

The desktop view shows the summary and freshness distribution. The mobile viewport adapts the summary cards to a narrower screen.

![Mobile synthetic sitemap dashboard](../assets/screenshots/chromium-mobile.png)

Additional captures include [tablet](../assets/screenshots/chromium-tablet.png) and [narrow mobile](../assets/screenshots/chromium-narrow.png). The images show the initial viewport. The complete report is available through the offline demo.

## Application architecture

```mermaid
flowchart TD
  CLI["CLI"] --> Config["TOML configuration"]
  Slack["Optional Flask Slack adapter"] --> Config
  CLI --> Run["Shared target execution"]
  Slack --> Run
  Run --> Limits["Run deadline and request budget"]
  Run --> Monitor["Sitemap monitor"]
  Limits --> Monitor
  Monitor --> HTTP["Secure HTTP client"]
  HTTP --> Policy["URL and DNS policy"]
  Monitor --> XML["Protected XML parser"]
  Monitor --> Fresh["Freshness classification"]
  Monitor --> Results["Target results"]
  Results --> Run
  Run --> Report["Typed run report"]
  Report --> Console["Console renderer"]
  Report --> JSON["JSON renderer"]
  Report --> HTML["HTML renderer"]
```

The CLI also supports an offline demo with a synthetic transport. Slack formats the typed report for its callback. See [application architecture](../architecture.md) and [Slack integration](../slack-integration.md).

## Monitoring lifecycle

```mermaid
flowchart TD
  A["Load and validate configuration"] --> B["Select configured targets"]
  B --> C["Apply shared deadline and request budget"]
  C --> D["Validate sitemap URL and origin"]
  D -->|Allowed| E["Resolve and validate all DNS answers"]
  E -->|Public addresses| F["Pin destination and verify TLS hostname"]
  F --> G["Retrieve with bounded bytes and redirects"]
  G --> H["Parse protected XML"]
  H --> I{"Sitemap index?"}
  I -->|Yes| J["Queue eligible children within limits"]
  J --> K["Skip visited documents and cycles"]
  K --> D
  I -->|No| L["Deduplicate page URLs and classify lastmod"]
  L --> M["Aggregate target diagnostics and status"]
  D -->|Rejected| N["Record failure or partial result"]
  E -->|Rejected or timed out| N
  F -->|TLS failure| N
  G -->|Limit or transport failure| N
  H -->|Invalid XML| N
  N --> M
  M --> O["Build typed report and render output"]
```

The monitor applies limits throughout traversal, including retries and redirect hops. A failed or incomplete target cannot be treated as fully healthy. The diagram summarizes per-document processing; a run can continue to other configured targets. See [security design](../security.md).

## Slack request and callback

```mermaid
sequenceDiagram
  participant S as Slack caller
  participant A as Flask adapter
  participant Q as Bounded job runner
  participant M as Monitor and report builder
  participant C as Callback delivery
  S->>A: Signed HTTP request
  A->>A: Verify timestamp and raw-body signature
  A->>A: Check workspace and user authorization
  alt Authentication or authorization fails
    A-->>S: Reject request
  else Authorized command
    A->>A: Validate command and callback URL
    A->>A: Reserve replay fingerprint and check rate
    alt Invalid, repeated or limited
      A-->>S: Safe rejection or retry message
    else Accepted for processing
      A->>Q: Submit bounded job
      alt Queue unavailable
        A->>A: Release replay reservation
        A-->>S: Busy response
      else Job accepted
        A-->>S: Prompt acknowledgement
        Q->>M: Run selected targets
        M-->>Q: Typed report or failure
        Q->>C: Deliver formatted result or safe error
        C->>C: Validate host, DNS and TLS destination
        C-->>S: HTTPS callback when delivery succeeds
      end
    end
  end
```

The callback goes to the validated Slack hook endpoint. Replay and rate state are process-local. Local tests use synthetic signatures and loopback TLS; real Slack integration has not been exercised.

## CI/CD configuration

```mermaid
flowchart TD
  Push["Main push"] --> CI["CI workflow"]
  PR["Pull request to main"] --> CI
  Manual["Manual dispatch"] --> CI
  Push --> Sec["Security workflow"]
  PR --> Sec
  Manual --> Sec
  Weekly["Weekly schedule"] --> Sec
  PerfDispatch["Manual performance dispatch"] --> Perf["Performance workflow"]
  CI --> Win["Windows regression"]
  CI --> Ubuntu["Ubuntu regression"]
  CI --> Browser["Six OS and browser combinations"]
  Win --> Gate["Coverage, lint, typing and build gates"]
  Ubuntu --> Gate
  Sec --> Scan["Secret, advisory, Bandit and SBOM gates"]
  Perf --> Stress["Performance and stress profile"]
  Perf --> Soak["Soak profile"]
  Gate --> Art["Evidence artifacts"]
  Browser --> Art
  Scan --> Art
  Stress --> Art
  Soak --> Art
  Depend["Dependabot configuration"] --> Updates["Weekly pip and Actions update proposals"]
```

The performance dispatch also offers a combined sequential profile. Jobs and update configuration are defined locally. GitHub-hosted, Linux and Dependabot execution remain NOT RUN. Windows commands and static workflow validation are documented in the [final CI report](../ci/phase06-final-ci-report.md).

## Test architecture

```mermaid
flowchart LR
  Unit["Unit and gate tests"] --> Core["Configuration, policy and reporting"]
  HTTP["HTTP and TLS integration"] --> Socket["Controlled loopback sockets"]
  E2E["Monitoring E2E"] --> Pipeline["Production execution and reports"]
  Slack["Slack integration and security"] --> Socket
  Slack --> Pipeline
  Browser["Playwright browser tests"] --> HTML["Local generated HTML and axe-core"]
  Extended["Performance, stress and soak"] --> Bounds["Bounded synthetic workloads"]
  Core --> Evidence["Assertions and evidence"]
  Socket --> Evidence
  Pipeline --> Evidence
  HTML --> Evidence
  Bounds --> Evidence
```

Quality, security and performance gate tests are included in the unit selection. Test layers describe scope and can share components.

## Unique test inventory

![Non-overlapping test inventory, 431 unique cases](../assets/charts/test-inventory.svg)

The categories contain 399 non-browser default cases, 13 browser cases, 18 performance/stress cases and one soak. Repeated engine executions do not increase the unique count.

## Production coverage

![Branch-aware coverage by production module with 90 percent threshold](../assets/charts/module-coverage.svg)

The chart uses the non-browser coverage JSON. The combined branch-aware result is 95.62% and all 28 modules meet the 90% minimum.

## Controlled performance observations

![Local soak counts, ACK p95 and queue depth](../assets/charts/local-soak.svg)

The Phase 06.4 local performance/stress profile passed 18 cases in 47.87 seconds. The five-minute synthetic soak completed 600 signed requests, jobs and local HTTPS callbacks. ACK p95 was 38.00 ms and queue depth after drain was zero. These observations do not establish production capacity or an SLA. Process RSS and OS handle profiling were unavailable. See the [final CI report](../ci/phase06-final-ci-report.md).

## Selected defect evidence

### HTML-03-D1 responsive overflow

These are fresh, isolated replays of the retained synthetic pre-fix HTML at 320 × 700. The second replay adds the documented wrapping rule to the temporary HTML. The original production code is unchanged.

![Replayed pre-fix diagnostic overflow](../assets/screenshots/responsive-before-replay.png)
*Before replay — document width 8,169 px; long diagnostic text extends beyond the viewport.*

![Replayed corrected diagnostic wrapping](../assets/screenshots/responsive-after-replay.png)
*After replay — document width 320 px; diagnostic text wraps.*

The historical PNG pair was byte-identical. The retained trace supplied the synthetic HTML for this replay. The regression is `test_report_remains_usable_and_page_does_not_overflow` in [responsive tests](../../tests/browser/test_dashboard_responsive.py).

### HTML-04-D1 badge contrast

The historical failed badge had a measured 1.71:1 contrast against the dark hero background. The fix uses white hero badge text and border. The [browser report](../qa/phase05-03-playwright-dashboard.md) records the initial finding and subsequent axe runs with zero violations and zero incomplete items across Chromium, Firefox and WebKit. The [automated accessibility tests](../../tests/browser/test_dashboard_accessibility.py) check axe and semantic structure. No distinct historical failure screenshot was retained. Automated checks do not establish complete WCAG compliance or manual assistive-technology verification.

## Security controls

```mermaid
flowchart TD
  URL["HTTPS URL policy"] --> DNS["Validate every DNS answer"]
  DNS --> Pin["Pin literal destination"]
  Pin --> TLS["Verify TLS hostname and certificate"]
  TLS --> Redirect["Revalidate bounded redirects"]
  Redirect --> XML["Defused XML and traversal limits"]
  Slack["Slack signature and timestamp"] --> Auth["Authorize workspace and user"]
  Auth --> Replay["Replay cache and rate limits"]
  Replay --> Queue["Bounded job queue"]
  Queue --> Callback["Validate callback host and destination"]
  XML --> Report["Redact sensitive URL values"]
  Report --> Escape["Escape HTML output"]
```

NET-08 remains PARTIAL because an in-flight OS resolver call cannot be forcibly cancelled. The fixed worker slots fail closed when saturated. No independent penetration test or security certification is claimed.

## Reproduction and limitations

See the [asset manifest](asset-manifest.md) for commands and source evidence. Linux, hosted workflows and Dependabot execution remain NOT RUN. Native Safari, physical devices, parallel isolation and manual accessibility verification remain open. Publication rights and owner risk acceptance remain unconfirmed. The [residual-risk register](../qa/residual-risk-register.md) remains authoritative.
