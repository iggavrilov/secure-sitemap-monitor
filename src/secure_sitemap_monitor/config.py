"""TOML loading and strict validation for the independent project foundation."""

from __future__ import annotations

import math
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

from secure_sitemap_monitor.models import AppConfig, Limits, SlackSettings, Target


class ConfigError(ValueError):
    """A safe, user-facing configuration error."""


def _mapping(value: object, field: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ConfigError(f"{field} must be a table")
    return value


def _keys(table: dict[str, object], allowed: set[str], field: str) -> None:
    unknown = sorted(set(table) - allowed)
    if unknown:
        raise ConfigError(f"unknown field in {field}: {unknown[0]}")


def _integer(table: dict[str, object], key: str, default: int, low: int, high: int) -> int:
    value = table.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ConfigError(f"{key} must be an integer from {low} through {high}")
    return value


def _number(table: dict[str, object], key: str, default: float, low: float, high: float) -> float:
    value = table.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        raise ConfigError(f"{key} must be a number from {low} through {high}")
    number = float(value)
    if not math.isfinite(number) or not low <= number <= high:
        raise ConfigError(f"{key} must be a number from {low} through {high}")
    return number


def _url(value: object, field: str) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise ConfigError(f"{field} must be a non-empty URL")
    try:
        parsed = urlsplit(value)
        _ = parsed.port
    except ValueError:
        raise ConfigError(f"{field} is malformed") from None
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ConfigError(f"{field} must be an HTTPS URL without embedded credentials")
    return value


def parse_config(data: object) -> AppConfig:
    """Validate decoded TOML data without making network requests."""
    root = _mapping(data, "root")
    _keys(root, {"targets", "limits", "slack"}, "root")
    raw_targets = root.get("targets")
    if not isinstance(raw_targets, list) or not raw_targets:
        raise ConfigError("targets must be a non-empty array of tables")
    targets: list[Target] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_targets):
        field = f"targets[{index}]"
        item = _mapping(raw, field)
        _keys(item, {"id", "name", "sitemap_url", "freshness_hours"}, field)
        identifier, name = item.get("id"), item.get("name")
        if not isinstance(identifier, str) or not identifier.strip():
            raise ConfigError(f"{field}.id must be a non-empty string")
        if identifier in seen:
            raise ConfigError(f"duplicate target id: {identifier}")
        if not isinstance(name, str) or not name.strip():
            raise ConfigError(f"{field}.name must be a non-empty string")
        freshness = item.get("freshness_hours", 24)
        if (
            isinstance(freshness, bool)
            or not isinstance(freshness, int)
            or not 1 <= freshness <= 8760
        ):
            raise ConfigError(f"{field}.freshness_hours must be from 1 through 8760")
        seen.add(identifier)
        targets.append(
            Target(
                identifier, name, _url(item.get("sitemap_url"), f"{field}.sitemap_url"), freshness
            )
        )

    raw_limits = _mapping(root.get("limits", {}), "limits")
    _keys(
        raw_limits,
        {
            "connect_timeout_seconds",
            "read_timeout_seconds",
            "operation_timeout_seconds",
            "max_response_bytes",
            "max_recursion_depth",
            "max_sitemaps",
            "max_requests",
            "retries",
            "global_concurrency",
            "per_host_concurrency",
        },
        "limits",
    )
    limits = Limits(
        _number(raw_limits, "connect_timeout_seconds", 3.0, 0.1, 60),
        _number(raw_limits, "read_timeout_seconds", 10.0, 0.1, 300),
        _number(raw_limits, "operation_timeout_seconds", 30.0, 0.1, 1800),
        _integer(raw_limits, "max_response_bytes", 5_000_000, 1024, 50_000_000),
        _integer(raw_limits, "max_recursion_depth", 5, 0, 20),
        _integer(raw_limits, "max_sitemaps", 100, 1, 10_000),
        _integer(raw_limits, "max_requests", 150, 1, 20_000),
        _integer(raw_limits, "retries", 2, 0, 5),
        _integer(raw_limits, "global_concurrency", 4, 1, 100),
        _integer(raw_limits, "per_host_concurrency", 2, 1, 50),
    )
    if limits.operation_timeout_seconds < max(
        limits.connect_timeout_seconds, limits.read_timeout_seconds
    ):
        raise ConfigError("operation_timeout_seconds must be at least each request timeout")
    if limits.per_host_concurrency > limits.global_concurrency:
        raise ConfigError("per_host_concurrency cannot exceed global_concurrency")

    raw_slack = _mapping(root.get("slack", {}), "slack")
    _keys(raw_slack, {"enabled", "signing_secret_env"}, "slack")
    enabled = raw_slack.get("enabled", False)
    env_name = raw_slack.get("signing_secret_env", "SLACK_SIGNING_SECRET")
    if not isinstance(enabled, bool):
        raise ConfigError("slack.enabled must be a boolean")
    if not isinstance(env_name, str) or not env_name.isidentifier() or not env_name.isupper():
        raise ConfigError("slack.signing_secret_env must be an uppercase environment variable name")
    return AppConfig(tuple(targets), limits, SlackSettings(enabled, env_name))


def load_config(path: str | Path) -> AppConfig:
    """Read and validate a TOML file, returning errors without exposing contents."""
    config_path = Path(path)
    try:
        with config_path.open("rb") as stream:
            data = tomllib.load(stream)
    except FileNotFoundError:
        raise ConfigError("configuration file not found") from None
    except (OSError, tomllib.TOMLDecodeError):
        raise ConfigError("configuration file could not be read or contains invalid TOML") from None
    return parse_config(data)
