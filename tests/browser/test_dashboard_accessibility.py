"""Automated and structural accessibility checks against generated reports."""

from __future__ import annotations

from pages.dashboard_page import DashboardPage
from playwright.sync_api import Page


def test_axe_and_semantic_structure_report_no_violations(
    page: Page, observations, reports, mixed_report_factory, axe_script, matrix_info
) -> None:
    html_path, _ = reports("accessibility", mixed_report_factory())
    DashboardPage(page).open(html_path)
    page.add_script_tag(path=str(axe_script))
    result = page.evaluate(
        """async () => {
            const scan = await axe.run(document, {
                runOnly: {
                    type: 'tag',
                    values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'best-practice']
                }
            });
            return {
                violations: scan.violations.map(item => ({
                    id: item.id,
                    impact: item.impact,
                    description: item.description,
                    nodes: item.nodes.map(node => ({html: node.html, summary: node.failureSummary}))
                })),
                passes: scan.passes.length,
                incomplete: scan.incomplete.map(item => ({
                    id: item.id,
                    impact: item.impact,
                    nodes: item.nodes.map(node => ({html: node.html, summary: node.failureSummary}))
                }))
            };
        }"""
    )
    print(f"AXE_ACCESSIBILITY {matrix_info} {result}")
    assert result["violations"] == []
    assert result["incomplete"] == []
    assert page.locator("html").get_attribute("lang") == "en"
    assert page.title().startswith("Sitemap Monitor Report —")
    assert page.get_by_role("main").count() == 1
    assert page.get_by_role("heading", level=1).count() == 1
    assert [page.locator(f"h{level}").count() for level in (1, 2, 3)] == [1, 4, 0]
    assert page.get_by_role("table").count() == 1
    assert page.get_by_role("columnheader").count() == 7
    assert page.locator(".badge").all_text_contents()
    assert page.locator("[aria-label^='Fresh:']").count() == 1
    assert observations.http_attempts == []
    assert observations.console_errors == []
    assert observations.page_errors == []
    assert observations.failed_requests == []


def test_no_interactive_controls_need_keyboard_focus(
    page, observations, reports, demo_report, matrix_info
) -> None:
    html_path, _ = reports("keyboard", demo_report)
    DashboardPage(page).open(html_path)
    focusables = page.locator(
        "a[href], button, input, select, textarea, [tabindex]:not([tabindex='-1'])"
    )
    assert focusables.count() == 0
    assert page.get_by_role("heading", name="Target overview").is_visible()
    assert observations.http_attempts == []
