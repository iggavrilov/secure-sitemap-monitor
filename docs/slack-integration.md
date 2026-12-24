# Optional Slack integration

The Flask slash-command adapter is an optional interface to the existing sitemap monitor. Install it with `python -m pip install -e ".[slack]"`. The CLI and monitoring library do not import Flask. The integration is created with a WSGI factory and does not start a server:

```text
secure_sitemap_monitor.slack:create_app()
```

Configure a production WSGI server and TLS termination according to the hosting platform. Do not run Flask's development server in production. The endpoint is `POST /slack/commands`; `GET /healthz` returns a small health response. Configuration failures stop app creation.

## Configuration

Set these environment variables through the deployment's secret/configuration store:

| Variable | Required | Purpose |
| --- | --- | --- |
| `SLACK_SIGNING_SECRET` | yes | Slack signing secret; never commit it or log it |
| `SLACK_ALLOWED_TEAM_IDS` | yes | Comma-separated Slack workspace IDs |
| `SLACK_ALLOWED_USER_IDS` | yes | Comma-separated permitted user IDs |
| `SLACK_ALLOWED_CHANNEL_IDS` | no | Optional comma-separated channel IDs; empty permits any channel in the allowed workspace |
| `SLACK_COMMAND_NAME` | no | Slash command name, default `/sitemap-check` |
| `SITEMAP_MONITOR_CONFIG` | no | TOML config path, default `config/example.toml` |

The example environment file contains empty placeholders. Populate the required IDs and secret only in the deployment environment. Team and user allowlists are required so a signed request alone cannot authorize arbitrary users.

## Commands and request flow

Supported text is `help`, `all`, or one configured target identifier. The adapter rejects URLs, shell-like syntax, unknown identifiers and extra arguments. `help` replies immediately. Monitoring requests are acknowledged quickly, then run through the same sequential monitor runner and send a private response through Slack's `response_url` capability.

The endpoint verifies Slack's signature over the exact raw request body before parsing form fields. It checks the timestamp window (default ±300 seconds), uses constant-time HMAC comparison, validates team/user and optional channel allowlists, and reserves an HMAC fingerprint in a bounded replay cache. Replay and rate-limit state is process-local. With multiple WSGI processes, each process has independent state; deploy a shared state service if cross-process replay/rate enforcement is required.

Default resource bounds are 8 KiB per request, two background workers, a queue of 16 jobs, and sliding-window limits of 60 requests globally, 30 per workspace, and 10 per user per minute. Replay and rate-limit maps are bounded. Saturation returns a safe retry message and releases the replay reservation when work was not accepted. Tune limits to deployment capacity.

## Callback delivery security

Delayed delivery accepts only HTTPS on port 443 for the exact `hooks.slack.com` hostname and the documented `/commands/...` path shape. It rejects credentials, query strings, fragments, alternate hosts and redirects. DNS answers are classified and the HTTPS socket connects to a validated literal address while TLS verification retains the Slack hostname. Resolution and delivery have bounded workers, deadlines, response sizes and timeouts. No environment proxy is used, and no retry is made. Slack response URLs are short-lived bearer capabilities; the adapter keeps them only in the in-memory job closure and never logs them. Standard Slack hooks are supported; GovSlack callback hosts are not.

Slack requires a request acknowledgement within three seconds. Its delayed response URL can be used up to five times within 30 minutes; this adapter makes one bounded delivery attempt. Slack's section text limit is 3,000 characters, so formatted result text is capped before delivery. See [Slack request signing](https://docs.slack.dev/authentication/verifying-requests-from-slack/), [slash commands](https://docs.slack.dev/interactivity/implementing-slash-commands/), [delayed responses](https://docs.slack.dev/interactivity/handling-user-interaction/), and [Block Kit section limits](https://docs.slack.dev/reference/block-kit/blocks/section-block/).

## Verification

Phase 05.4 adds actual signed HTTP requests through a threaded WSGI server bound to IPv4 loopback, plus local TLS callback delivery to an ephemeral loopback receiver. These tests inject synthetic signing secrets, identities, resolver answers, CA trust, and an exact loopback callback address validator. Production defaults still require public DNS answers and the exact `hooks.slack.com:443` callback policy. No real Slack endpoint or monitoring target is contacted. See [the Phase 05.4 report](qa/phase05-04-slack-integration.md).

Tests do not establish real Slack network behavior or production WSGI deployment latency. Replay and rate state remains process-local. The worker pool bounds active Slack jobs, and each monitoring run applies its configured request, deadline, and concurrency limits; with multiple simultaneous jobs, per-run concurrency bounds apply independently. Validate deployment ingress, process count, aggregate sizing and secret management before enabling a Slack app. No Slack app or workspace was created or configured.

Phase 05.5 added three repeated bounded local queue/load profiles and one five-minute signed-request soak with real local HTTPS callbacks. The configured two workers and four queue slots were respected; all 600 soak callbacks completed, and 12 injected monitoring errors returned safe callbacks. These synthetic results do not establish production Slack or deployment performance. See the [Phase 05.5 report](qa/phase05-05-performance-reliability.md).
