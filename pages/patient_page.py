from __future__ import annotations

from playwright.sync_api import Frame, FrameLocator, Locator, Page

from pages.base_page import BasePage


class PatientPage(BasePage):
    def __init__(self, page: Page):
        super().__init__(page)
        self.form: Frame | None = None
        self.search_results: FrameLocator | None = None
        self.dashboard: Frame | None = None

    def open_registration(self) -> None:
        """Open Patient -> New/Search form inside its dedicated iframe."""
        self.page.get_by_text("Patient", exact=True).first.click()
        self.form = self.wait_for_frame_navigation(
            "/interface/new/new.php",
            lambda: self.page.get_by_text("New/Search", exact=True).click(),
        )
        self.form.locator("#form_fname").wait_for()

    def fill_patient(self, patient: dict) -> None:
        self.form.locator("#form_fname").fill(patient["first_name"])
        self.form.locator("#form_lname").fill(patient["last_name"])
        self.form.locator("#form_DOB").fill(patient["dob"])
        self.form.locator("#form_sex").select_option(patient["sex"])

    def create_patient(self, patient: dict) -> None:
        self.open_registration()
        self.fill_patient(patient)
        popup = self.wait_for_frame_navigation(
            "new_search_popup.php",
            lambda: self.form.get_by_text("Create New Patient", exact=True).click(),
        )
        popup.get_by_text("Confirm Create New Patient").wait_for()
        self.dashboard = self.wait_for_frame_navigation(
            "/summary/demographics.php",
            lambda: popup.get_by_text("Confirm Create New Patient").click(),
        )
        self.dashboard.get_by_text("Medical Record Dashboard", exact=False).wait_for()

    def search_by_last_name(self, last_name: str) -> None:
        self.open_registration()
        self.form.locator("#form_lname").fill(last_name)
        self.form.get_by_text("Search", exact=True).last.click()
        modal_iframe = self.page.locator("iframe#modalframe")
        modal_iframe.wait_for(state="visible")
        self.search_results = self.page.frame_locator("iframe#modalframe")
        self.search_results.get_by_text(last_name, exact=False).first.wait_for()

    def select_patient_from_search(self, last_name: str) -> None:
        """Select a matched patient row from the search modal and open their dashboard."""
        self.search_by_last_name(last_name)
        self.dashboard = self.wait_for_frame_navigation(
            "/summary/demographics.php",
            lambda: self.search_results.get_by_text(last_name, exact=False).first.click(),
        )
        self.dashboard.get_by_text("Medical Record Dashboard", exact=False).wait_for()

    def try_create_without_first_name(self, patient: dict) -> None:
        self.open_registration()
        self.form.locator("#form_lname").fill(patient["last_name"])
        self.form.locator("#form_DOB").fill(patient["dob"])
        self.form.locator("#form_sex").select_option(patient["sex"])
        self.form.get_by_text("Create New Patient", exact=True).click()

    @property
    def first_name_field(self) -> Locator:
        return self.form.locator("#form_fname")

    @property
    def registration_button(self) -> Locator:
        return self.form.get_by_text("Create New Patient", exact=True)

    def search_match(self, last_name: str) -> Locator:
        return self.search_results.get_by_text(last_name, exact=False).first

    def close_search_results(self) -> None:
        self.page.locator(".modal-content:has(iframe#modalframe) .closeDlgIframe").click()
        self.page.locator("iframe#modalframe").wait_for(state="hidden")

    def selected_patient(self, last_name: str) -> Locator:
        return self.page.get_by_text(last_name, exact=False).first
