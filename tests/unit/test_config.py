"""Offline tests for strict configuration validation."""

import pytest

from secure_sitemap_monitor.config import ConfigError, parse_config


def valid_data() -> dict[str, object]:
    return {
        "targets": [
            {"id": "alpha", "name": "Alpha", "sitemap_url": "https://example.com/sitemap.xml"}
        ]
    }


def test_valid_and_multiple_targets() -> None:
    data = valid_data()
    data["targets"] = [
        *data["targets"],
        {
            "id": "beta",
            "name": "Beta",
            "sitemap_url": "https://example.org/map.xml",
            "freshness_hours": 12,
        },
    ]
    config = parse_config(data)
    assert len(config.targets) == 2
    assert config.slack.enabled is False


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"targets": []},
        {"targets": [{"id": "a", "name": "A"}]},
        {"targets": [{"id": "", "name": "A", "sitemap_url": "https://example.com"}]},
        {"targets": [{"id": "a", "name": " ", "sitemap_url": "https://example.com"}]},
    ],
)
def test_missing_or_empty_target_fields(data: dict[str, object]) -> None:
    with pytest.raises(ConfigError):
        parse_config(data)


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/s.xml",
        "file:///tmp/a",
        "https://user:pass@example.com/x",
        "https://",
        "https://example.com:99999/x",
        "not-a-url",
    ],
)
def test_rejects_invalid_urls(url: str) -> None:
    data = valid_data()
    data["targets"] = [{"id": "a", "name": "A", "sitemap_url": url}]
    with pytest.raises(ConfigError):
        parse_config(data)


def test_duplicate_id_and_unknown_fields_rejected() -> None:
    data = valid_data()
    data["targets"] = [*data["targets"], *data["targets"]]
    with pytest.raises(ConfigError, match="duplicate"):
        parse_config(data)
    with pytest.raises(ConfigError, match="unknown field"):
        parse_config({**valid_data(), "secret": "do-not-print"})


@pytest.mark.parametrize("hours", [0, -1, 8761, True, "24"])
def test_freshness_bounds(hours: object) -> None:
    data = valid_data()
    data["targets"] = [
        {"id": "a", "name": "A", "sitemap_url": "https://example.com", "freshness_hours": hours}
    ]
    with pytest.raises(ConfigError):
        parse_config(data)


@pytest.mark.parametrize(
    "key,value",
    [
        ("connect_timeout_seconds", 0),
        ("connect_timeout_seconds", 60.1),
        ("read_timeout_seconds", float("nan")),
        ("retries", -1),
        ("retries", 6),
        ("max_response_bytes", 1023),
        ("max_response_bytes", 50_000_001),
        ("max_recursion_depth", -1),
        ("max_recursion_depth", 21),
        ("global_concurrency", 0),
        ("per_host_concurrency", 51),
    ],
)
def test_limit_boundaries(key: str, value: object) -> None:
    with pytest.raises(ConfigError):
        parse_config({**valid_data(), "limits": {key: value}})


def test_inconsistent_limits_rejected() -> None:
    with pytest.raises(ConfigError, match="operation_timeout"):
        parse_config({**valid_data(), "limits": {"read_timeout_seconds": 40}})
    with pytest.raises(ConfigError, match="per_host_concurrency"):
        parse_config(
            {**valid_data(), "limits": {"global_concurrency": 1, "per_host_concurrency": 2}}
        )


def test_secret_not_in_error_or_repr() -> None:
    secret = "fixture-secret-value"
    with pytest.raises(ConfigError) as error:
        parse_config({"targets": [{"id": "x", "name": "x", "sitemap_url": secret}]})
    assert secret not in str(error.value)
    assert secret not in repr(parse_config(valid_data()))
