# Contributing

Use English for code, comments, documentation, and commit messages. Add deterministic offline tests for behavior changes. Do not add real credentials, private configuration, or live-target tests. Run the local CI commands in the [README](README.md#automated-testing) before proposing changes. The workflow's non-browser selection retains controlled HTTP/TLS and local Slack integration tests; run browser, performance, stress, and soak profiles separately when changing those areas. Explain any new dependency and keep configuration errors free of secret values.

## Release checks

Run the non-browser coverage gate, all three Playwright engines, security audits, and the opt-in performance and soak profiles before proposing a release. Keep the package version and runtime version aligned. Review the dependency lock and immutable action pins, and never commit private reports or credentials.
