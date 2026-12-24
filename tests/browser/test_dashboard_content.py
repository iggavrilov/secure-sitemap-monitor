"""Verify production report contents against independent synthetic expectations."""

from __future__ import annotations

import json

from pages.dashboard_page import DashboardPage
from playwright.sync_api import Page


def _assert_no_runtime_errors(observations) -> None:
    assert observations.console_errors == []
    assert observations.page_errors == []
    assert observations.failed_requests == []


def test_demo_report_summary_table_and_json_agree(
    page: Page, observations, demo_report, reports, matrix_info
) -> None:
    html_path, json_path = reports("demo", demo_report)
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    expected = {
        "target_count": 5,
        "healthy_targets": 2,
        "warning_targets": 2,
        "failed_targets": 1,
        "sitemap_documents": 4,
        "url_entries": 5,
        "fresh_entries": 3,
        "stale_entries": 1,
        "missing_lastmod": 1,
        "invalid_lastmod": 0,
        "future_lastmod": 0,
        "duplicate_urls": 1,
        "request_attempts": 5,
    }
    dashboard = DashboardPage(page)
    dashboard.open(html_path)

    assert dashboard.heading().is_visible()
    assert "Sitemap Monitor Report — FAILED" in page.title()
    assert (
        "SYNTHETIC DEMONSTRATION DATA"
        in page.get_by_text(
            "SYNTHETIC DEMONSTRATION DATA — not live monitoring", exact=True
        ).inner_text()
    )
    assert "Version 0.1.0.dev0" in page.locator("header.hero").inner_text()
    assert "Schema 1.0" in page.locator("header.hero").inner_text()
    assert "Duration 0.010s" in page.locator("header.hero").inner_text()
    for key, value in expected.items():
        assert payload["summary"][key] == value
    labels = {
        "Targets": 5,
        "Healthy": 2,
        "Warnings": 2,
        "Failed": 1,
        "Sitemaps": 4,
        "URL entries": 5,
        "Fresh": 3,
        "Stale": 1,
        "Duplicates": 1,
        "HTTP attempts": 5,
    }
    for label, value in labels.items():
        assert dashboard.summary_value(label) == str(value)
    assert dashboard.target_rows().count() == 6
    assert page.get_by_role("cell", name="demo-failure", exact=False).is_visible()
    assert page.get_by_text("sitemap retrieval failed").is_visible()
    assert page.locator(".bar .seg").count() == 3
    assert page.locator(".bar .seg").nth(0).get_attribute("aria-label") == "Fresh: 3"
    assert observations.http_attempts == []
    _assert_no_runtime_errors(observations)


def test_mixed_partial_unicode_and_independent_expected_counts(
    page: Page, observations, reports, mixed_report_factory, matrix_info
) -> None:
    report = mixed_report_factory()
    html_path, json_path = reports("mixed", report)
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    expected = {
        "target_count": 3,
        "healthy_targets": 1,
        "warning_targets": 1,
        "failed_targets": 1,
        "sitemap_documents": 2,
        "url_entries": 5,
        "fresh_entries": 2,
        "stale_entries": 1,
        "missing_lastmod": 1,
        "invalid_lastmod": 1,
        "future_lastmod": 0,
        "duplicate_urls": 1,
        "request_attempts": 3,
    }
    assert payload["summary"] == expected

    dashboard = DashboardPage(page)
    dashboard.open(html_path)
    for key, value in {
        "Targets": 3,
        "Healthy": 1,
        "Warnings": 1,
        "Failed": 1,
        "Sitemaps": 2,
        "URL entries": 5,
        "Fresh": 2,
        "Stale": 1,
        "Duplicates": 1,
        "HTTP attempts": 3,
    }.items():
        assert dashboard.summary_value(key) == str(value)
    rows = page.get_by_role("table").get_by_role("row")
    assert rows.count() == 4
    assert page.get_by_text("(partial)").is_visible()
    assert page.get_by_text("東京 — Δοκιμή").is_visible()
    assert page.locator(".bar .seg").count() == 4
    legend = page.locator(".legend").inner_text()
    assert "Invalid lastmod: 1" in legend
    assert "Future lastmod: 0" in legend
    assert page.locator(".diagnostics li").count() == 2
    assert "synthetic_failure" in page.locator(".diagnostics").inner_text()
    assert observations.http_attempts == []
    _assert_no_runtime_errors(observations)


def test_empty_and_zero_url_reports_have_finite_empty_freshness(
    page: Page, observations, reports, empty_report_case, zero_url_report_case, matrix_info
) -> None:
    empty_html, empty_json = reports("empty", empty_report_case)
    empty_payload = json.loads(empty_json.read_text(encoding="utf-8"))
    assert empty_payload["summary"]["target_count"] == 0
    assert empty_payload["summary"]["url_entries"] == 0
    dashboard = DashboardPage(page)
    dashboard.open(empty_html)
    assert dashboard.summary_value("Targets") == "0"
    assert "No targets in this report." in page.get_by_role("table").inner_text()
    assert "No diagnostics." in page.locator("section[aria-labelledby='diagnostics']").inner_text()
    assert page.locator(".bar .seg").count() == 0
    bar_style = page.locator(".bar").get_attribute("style") or ""
    assert "NaN" not in bar_style
    assert "Infinity" not in bar_style

    zero_html, zero_json = reports("zero-url", zero_url_report_case)
    zero_payload = json.loads(zero_json.read_text(encoding="utf-8"))
    assert zero_payload["summary"]["target_count"] == 1
    assert zero_payload["summary"]["url_entries"] == 0
    dashboard.open(zero_html)
    assert dashboard.summary_value("URL entries") == "0"
    assert dashboard.target_rows().count() == 2
    assert observations.http_attempts == []
    _assert_no_runtime_errors(observations)


def test_large_diagnostic_collection_is_capped_only_in_html(
    page: Page, observations, reports, mixed_report_factory, matrix_info
) -> None:
    report = mixed_report_factory(diagnostic_count=205)
    html_path, json_path = reports("many-diagnostics", report)
    dashboard = DashboardPage(page)
    dashboard.open(html_path)
    html_text = page.locator("section[aria-labelledby='diagnostics']")
    assert "Showing 100 of 205 diagnostics" in html_text.inner_text()
    assert page.locator(".diagnostics li").count() == 100
    json_payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert len(json_payload["targets"][0]["diagnostics"]) == 205
    assert observations.http_attempts == []
    _assert_no_runtime_errors(observations)
