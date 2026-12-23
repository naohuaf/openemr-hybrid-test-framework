from __future__ import annotations

from playwright.sync_api import Error, Page, TimeoutError as PlaywrightTimeoutError

from config.settings import Settings, get_settings


class LoginPage:
    def __init__(self, page: Page, settings: Settings | None = None):
        self.page = page
        self.settings = settings or get_settings()
        self.username = page.locator('input[name="authUser"]')
        self.password = page.locator('input[name="clearPass"]')
        self.login_button = page.locator('form button[type="submit"]').first
        self.patient_menu = page.get_by_text("Patient", exact=True).first
        self.error_banner = page.locator(".login-failure, .alert-danger").first

    def _dismiss_registration_modal_if_present(self) -> None:
        modal = self.page.locator(".product-registration-modal.show")
        if modal.count() > 0:
            close_btn = modal.locator('button[data-dismiss="modal"], .close, .btn-secondary').first
            if close_btn.count() > 0:
                close_btn.click()
                modal.wait_for(state="hidden", timeout=5000)

    def open(self) -> None:
        url = self.settings.login_url
        fallback = f"{self.settings.base_url}/"
        for attempt, target in enumerate((url, url, fallback)):
            try:
                self.page.goto(target, wait_until="domcontentloaded")
            except Error as exc:
                transient = (
                    "ERR_CONNECTION_CLOSED",
                    "ERR_CONNECTION_RESET",
                    "ERR_EMPTY_RESPONSE",
                    "chrome-error://chromewebdata/",
                    "is interrupted by another navigation",
                )
                if not any(marker in str(exc) for marker in transient):
                    raise
            try:
                self.username.wait_for(timeout=10000)
                break
            except PlaywrightTimeoutError:
                if attempt == 2:
                    raise

        self._dismiss_registration_modal_if_present()
        language = self.page.locator('select[name="languageChoice"]')
        if language.count():
            language.select_option("1")

    def login(self, password: str | None = None, username: str | None = None) -> None:
        self._dismiss_registration_modal_if_present()
        user = self.settings.admin_user if username is None else username
        pwd = self.settings.admin_pass if password is None else password
        self.username.fill(user)
        self.password.fill(pwd)
        self.login_button.click()
