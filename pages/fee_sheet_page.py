from __future__ import annotations

from decimal import Decimal

from playwright.sync_api import Frame, Locator, Page, Response

from pages.base_page import BasePage


class FeeSheetPage(BasePage):
    def __init__(self, page: Page):
        super().__init__(page)
        self.frame: Frame | None = None
        self.last_save_response: Response | None = None

    def open_from_visit(self, visit_forms: Frame) -> None:
        visit_forms.get_by_text("Administrative", exact=True).click()
        self.frame = self.wait_for_frame_navigation(
            "formname=fee_sheet",
            lambda: visit_forms.get_by_text("Fee Sheet", exact=True).click(),
        )
        self.frame.get_by_text(
            "Selected Fee Sheet Codes and Charges for Current Encounter"
        ).wait_for()

    def choose_established_detailed_option(self) -> None:
        """Open Established Patient picker and toggle Detailed (CPT4 99213) before clicking OK."""
        self.frame.get_by_role("button", name="Established Patient").click()
        self.frame.locator(".code-choice:visible").filter(has_text="Detailed").first.click()

    def click_code_picker_ok(self) -> None:
        self.frame.get_by_role("button", name="OK", exact=True).click()

    def select_established_detailed_code(self) -> Response:
        """Select CPT4 99213 and wait until OpenEMR finishes materializing bill[0] with a DB id."""
        self.choose_established_detailed_option()
        with self.page.expect_response(
            lambda r: "/forms/fee_sheet/new.php" in r.url and r.request.method == "POST"
        ) as resp_info:
            self.click_code_picker_ok()
        self.frame.locator('input[name="bill[0][id]"]:not([value=""])').wait_for(state="attached")
        self.frame.locator('input[name="bill[0][price]"]').wait_for()
        return resp_info.value

    def click_save_stay(self) -> None:
        self.frame.locator('[name="bn_save_stay"]').click()

    def add_charge(self, amount: str = "100.00") -> Response:
        """Add built-in CPT4 99213 charge, persist price, and return final save HTTP response."""
        self.select_established_detailed_code()
        self.frame.locator('input[name="bill[0][price]"]').fill(amount)
        resp = self._save_current()

        saved_amount = format(Decimal(amount).normalize(), "f")
        self.frame.locator('input[name="bill[0][id]"]:not([value=""])').wait_for(state="attached")
        self.frame.locator(f'input[name="bill[0][price]"][value="{saved_amount}"]').wait_for()
        return resp

    def _save_current(self) -> Response:
        """Click Save Current and wait for /forms/fee_sheet/new.php POST response."""
        with self.page.expect_response(
            lambda r: "/forms/fee_sheet/new.php" in r.url and r.request.method == "POST"
        ) as resp_info:
            self.click_save_stay()
        self.last_save_response = resp_info.value
        self.frame.wait_for_load_state("load")
        self.frame.locator('input[name="bill[0][price]"]').wait_for()
        return self.last_save_response

    @property
    def price(self) -> Locator:
        return self.frame.locator('input[name="bill[0][price]"]')

    @property
    def code(self) -> Locator:
        return self.frame.locator('input[name="bill[0][code]"]')
