"""Print-media layout checks using Chromium's emulated print environment."""

from __future__ import annotations

from pages.dashboard_page import DashboardPage
from playwright.sync_api import Page


def test_print_media_keeps_status_table_and_dashboard_sections_visible(
    page: Page,
    observations,
    reports,
    mixed_report_factory,
    browser_screenshot_dir,
    matrix_info,
) -> None:
    html_path, _ = reports("print", mixed_report_factory())
    DashboardPage(page).open(html_path)
    page.emulate_media(media="print")
    assert page.get_by_role("heading", name="Sitemap Monitor").is_visible()
    assert page.get_by_role("table").is_visible()
    assert page.get_by_role("heading", name="Diagnostics").is_visible()
    assert (
        page.locator("body").evaluate("element => getComputedStyle(element).backgroundColor")
        == "rgb(255, 255, 255)"
    )
    assert page.locator("main").evaluate("element => getComputedStyle(element).maxWidth") == "none"
    assert (
        page.locator(".hero").evaluate("element => getComputedStyle(element).printColorAdjust")
        == "exact"
    )
    assert page.locator("html").evaluate("element => element.scrollWidth <= innerWidth")
    if matrix_info["browser"] == "chromium":
        pdf = browser_screenshot_dir.parent / "print-preview.pdf"
        page.pdf(path=str(pdf), print_background=True)
        assert pdf.is_file() and pdf.stat().st_size > 10_000
    assert observations.http_attempts == []
    assert observations.console_errors == []
    assert observations.page_errors == []
