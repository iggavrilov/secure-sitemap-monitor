# Security policy

The security workflow scans Git history and the tracked snapshot for secrets, audits locked Python dependencies, runs Bandit, and validates the CycloneDX SBOM. Hosted checks passed during release preparation. See [security design](docs/security.md) for scope and limitations.

Do not include credentials, callback URLs, or private data in an issue. For a suspected vulnerability, contact the repository owner through an available private channel with a concise synthetic reproduction. GitHub private vulnerability reporting is currently disabled.

Version 1.0.0 is a portfolio release. No response-time or production-support commitment is established. Browser binaries and test-only JavaScript require separate review.
