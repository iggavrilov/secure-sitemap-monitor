"""Responsive viewport and data-usability checks in a real browser."""

from __future__ import annotations

import pytest
from pages.dashboard_page import DashboardPage
from playwright.sync_api import Page

VIEWPORTS = (
    pytest.param(1440, 900, "desktop", id="desktop-1440x900"),
    pytest.param(768, 1024, "tablet", id="tablet-768x1024"),
    pytest.param(390, 844, "mobile", id="mobile-390x844"),
    pytest.param(320, 700, "narrow", id="narrow-320x700"),
)


@pytest.mark.parametrize(("width", "height", "label"), VIEWPORTS)
def test_report_remains_usable_and_page_does_not_overflow(
    page: Page,
    observations,
    reports,
    mixed_report_factory,
    browser_screenshot_dir,
    matrix_info,
    width: int,
    height: int,
    label: str,
) -> None:
    page.set_viewport_size({"width": width, "height": height})
    report = mixed_report_factory(diagnostic_count=12, long_diagnostic=True)
    html_path, _ = reports(f"responsive-{label}", report)
    dashboard = DashboardPage(page)
    dashboard.open(html_path)

    assert dashboard.heading().is_visible()
    assert dashboard.section("Executive summary").is_visible()
    assert dashboard.summary_value("Targets") == "3"
    assert page.get_by_text("(partial)").is_visible()
    assert page.get_by_role("heading", name="Freshness distribution").is_visible()
    assert page.locator(".bar").is_visible()
    assert page.locator(".legend").is_visible()
    assert page.get_by_role("heading", name="Diagnostics").is_visible()
    assert page.locator("footer").is_visible()
    sizes = page.evaluate(
        """() => ({
            viewport: document.documentElement.clientWidth,
            page: document.documentElement.scrollWidth,
            body: document.body.scrollWidth,
            tableViewport: document.querySelector('.table-wrap').clientWidth,
            tableContent: document.querySelector('.table-wrap').scrollWidth
        })"""
    )
    assert sizes["page"] <= sizes["viewport"], sizes
    assert sizes["body"] <= sizes["viewport"], sizes

    table = page.locator(".table-wrap")
    if sizes["tableContent"] > sizes["tableViewport"]:
        table.evaluate("element => { element.scrollLeft = element.scrollWidth; }")
        assert table.evaluate("element => element.scrollLeft > 0")
        last_heading = page.get_by_role("columnheader", name="Duration")
        bounds = last_heading.evaluate(
            "element => ({"
            "left: element.getBoundingClientRect().left, "
            "right: element.getBoundingClientRect().right})"
        )
        container = table.evaluate(
            "element => ({"
            "left: element.getBoundingClientRect().left, "
            "right: element.getBoundingClientRect().right})"
        )
        assert bounds["right"] <= container["right"] + 1
        assert bounds["left"] >= container["left"] - 1
        assert table.get_by_role("columnheader", name="Target").count() == 1

    screenshot = browser_screenshot_dir / f"{matrix_info['browser']}-{label}.png"
    page.screenshot(path=str(screenshot), animations="disabled")
    assert screenshot.is_file() and screenshot.stat().st_size > 10_000
    assert observations.http_attempts == []
    assert observations.console_errors == []
    assert observations.page_errors == []
    assert observations.failed_requests == []
