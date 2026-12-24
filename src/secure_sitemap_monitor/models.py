"""Typed configuration models for the monitoring foundation."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Target:
    """A configured sitemap target."""

    identifier: str
    name: str
    sitemap_url: str
    freshness_hours: int


@dataclass(frozen=True, slots=True)
class Limits:
    """Resource limits applied by future monitoring components."""

    connect_timeout_seconds: float = 3.0
    read_timeout_seconds: float = 10.0
    operation_timeout_seconds: float = 30.0
    max_response_bytes: int = 5_000_000
    max_recursion_depth: int = 5
    max_sitemaps: int = 100
    max_requests: int = 150
    retries: int = 2
    global_concurrency: int = 4
    per_host_concurrency: int = 2


@dataclass(frozen=True, slots=True)
class SlackSettings:
    """Optional secret-free Slack configuration metadata."""

    enabled: bool = False
    signing_secret_env: str = "SLACK_SIGNING_SECRET"


@dataclass(frozen=True, slots=True)
class AppConfig:
    """Validated application configuration."""

    targets: tuple[Target, ...]
    limits: Limits
    slack: SlackSettings
