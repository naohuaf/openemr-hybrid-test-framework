from __future__ import annotations

from playwright.sync_api import Frame, Locator, Page

from config.settings import Settings, get_settings
from pages.base_page import BasePage


class EncounterPage(BasePage):
    def __init__(self, page: Page, settings: Settings | None = None):
        super().__init__(page)
        self.settings = settings or get_settings()
        self.form: Frame | None = None
        self.forms: Frame | None = None

    def create_visit(self, reason: str = "Synthetic UI automation visit") -> None:
        """Create a new visit for the active patient via Patient -> Visits -> Create Visit."""
        self.page.get_by_text("Patient", exact=True).first.click()
        self.page.get_by_text("Visits", exact=True).first.hover()
        self.form = self.wait_for_frame_navigation(
            "/forms/newpatient/new.php",
            lambda: self.page.get_by_text("Create Visit", exact=True).first.click(),
        )
        self.form.locator("#pc_catid").select_option(label="Office Visit")
        self.form.locator("#facility_id_sel").select_option(label=self.settings.facility_name)
        self.form.locator("#billing_facility").select_option(label=self.settings.facility_name)
        self.form.locator("#reason").fill(reason)

        with self.accept_dialogs():
            self.forms = self.wait_for_frame_navigation(
                "/encounter/forms.php",
                lambda: self.form.locator("#saveEncounter").click(),
            )
        self.forms.get_by_text("Visit Summary", exact=False).wait_for()

    def open_existing_visit(self, reason_text: str) -> None:
        """Open an API-created visit for the currently selected patient via Visit History."""
        self.page.get_by_text("Patient", exact=True).first.click()
        self.page.get_by_text("Visits", exact=True).first.hover()
        history_frame = self.wait_for_frame_navigation(
            "/history/encounters.php",
            lambda: self.page.get_by_text("Visit History", exact=True).first.click(),
        )
        target_row = history_frame.locator("tr.encrow").filter(has_text=reason_text).first
        target_row.wait_for()
        self.forms = self.wait_for_frame_navigation(
            "/encounter/forms.php",
            lambda: target_row.click(),
        )
        self.forms.get_by_text("Visit Summary", exact=False).wait_for()

    @property
    def visit_summary(self) -> Locator:
        return self.forms.get_by_text("Visit Summary", exact=False)
