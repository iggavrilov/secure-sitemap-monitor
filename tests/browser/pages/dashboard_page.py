"""Semantic locators for the production HTML report."""

from pathlib import Path

from playwright.sync_api import Page


class DashboardPage:
    def __init__(self, page: Page) -> None:
        self.page = page

    def open(self, path: Path) -> None:
        self.page.goto(path.resolve().as_uri(), wait_until="load")

    def heading(self, name: str = "Sitemap Monitor"):
        return self.page.get_by_role("heading", name=name, level=1)

    def section(self, name: str):
        return self.page.get_by_role("heading", name=name, level=2)

    def summary_value(self, label: str) -> str:
        card = self.page.locator(".card").filter(has=self.page.get_by_text(label, exact=True))
        return card.locator(".value").inner_text()

    def target_rows(self):
        return self.page.get_by_role("table").get_by_role("row")
