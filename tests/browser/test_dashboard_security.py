"""Verify hostile synthetic report values stay inert in actual browser parsing."""

from __future__ import annotations

from pages.dashboard_page import DashboardPage
from playwright.sync_api import Page


def test_malicious_report_text_is_inert_and_sensitive_values_are_redacted(
    page: Page, observations, reports, mixed_report_factory, matrix_info
) -> None:
    page.add_init_script("window.__reportXss = 0")
    report = mixed_report_factory(diagnostic_count=3, malicious=True)
    html_path, json_path = reports("security", report)
    DashboardPage(page).open(html_path)

    assert page.locator("script").count() == 0
    assert page.locator("img, iframe, object, embed").count() == 0
    assert page.locator("[onerror], [onload], [onfocus], [onclick]").count() == 0
    assert page.evaluate("window.__reportXss") == 0
    assert "<script>window.__reportXss = 1</script>" in page.locator("body").inner_text()
    assert 'onerror="window.__reportXss = 2"' in page.locator("body").inner_text()
    assert page.locator("a[href^='javascript:']").count() == 0
    assert page.locator("a").count() == 0
    assert "secret-canary" not in page.content()
    assert "secret-canary" not in json_path.read_text(encoding="utf-8")
    assert "[redacted]" in page.locator("body").inner_text()
    assert "Authorization:" not in page.content()
    assert "<urlset" not in page.content()
    assert observations.dialogs == []
    assert observations.http_attempts == []
    assert observations.navigations == [html_path.resolve().as_uri()]
    assert observations.console_errors == []
    assert observations.page_errors == []


def test_demo_report_contains_no_external_assets_or_requests(
    page: Page, observations, reports, demo_report, matrix_info
) -> None:
    html_path, _ = reports("offline-assets", demo_report)
    DashboardPage(page).open(html_path)
    assert page.locator("script, link[rel='stylesheet'], iframe, img, video, audio").count() == 0
    assert observations.http_attempts == []
    assert observations.failed_requests == []
    assert observations.console_errors == []
    assert observations.page_errors == []
