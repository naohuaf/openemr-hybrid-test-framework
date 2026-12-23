from __future__ import annotations

from decimal import Decimal

from playwright.sync_api import Frame, Locator, Page, Response

from pages.base_page import BasePage


class BillingPage(BasePage):
    def __init__(self, page: Page):
        super().__init__(page)
        self.payment: Frame | None = None
        self.receipt: Frame | None = None
        self.last_payment_response: Response | None = None

    def open_payment(self) -> None:
        fees_menu = self.page.get_by_text("Fees", exact=True).first
        payment_item = self.page.get_by_text("Payment", exact=True).first
        fees_menu.hover()
        if not payment_item.is_visible():
            fees_menu.click()
        payment_item.wait_for(state="visible")
        self.payment = self.wait_for_frame_navigation(
            "/front_payment.php",
            lambda: payment_item.click(),
        )
        self.charge.wait_for()

    @property
    def encounter_row(self) -> Locator:
        return self.payment.locator('tr:has(td[id^="td_charges_"])').first

    @property
    def charge(self) -> Locator:
        return self.encounter_row.locator('td[id^="td_charges_"]')

    @property
    def balance(self) -> Locator:
        return self.encounter_row.locator('td[id^="duept_"]')

    def balance_amount(self) -> Decimal:
        return Decimal(self.balance.inner_text().replace(",", "").strip())

    def enter_payment(self, amount: str) -> None:
        """Record a cash invoice payment for the current encounter."""
        self.payment.locator("#form_method").select_option(label="Cash")
        self.payment.locator("#radio_type_of_payment2").check()
        self.encounter_row.locator('input[id^="paying_"]').fill(amount)

    def click_generate_invoice(self) -> None:
        self.payment.get_by_role("button", name="Generate Invoice").click()

    def generate_invoice(self) -> Response:
        """Submit payment, intercept /front_payment.php POST response, and wait for receipt."""
        with self.accept_dialogs():
            with self.page.expect_response(
                lambda r: "/front_payment.php" in r.url and r.request.method == "POST"
            ) as resp_info:
                self.receipt = self.wait_for_frame_navigation(
                    "/front_payment.php",
                    self.click_generate_invoice,
                )

        self.last_payment_response = resp_info.value
        self.receipt.get_by_text("Invoice No.", exact=True).wait_for()
        return self.last_payment_response

    @property
    def invoice_number(self) -> Locator:
        return self.receipt.get_by_text("Invoice No.", exact=True)
