"""Web login smoke & negative authentication E2E tests."""

from __future__ import annotations

import allure
import pytest
from playwright.sync_api import expect

from config.settings import Settings
from pages.login_page import LoginPage

pytestmark = [pytest.mark.e2e, allure.feature("Authentication")]


@pytest.mark.smoke
def test_admin_login_success(page, settings: Settings):
    login = LoginPage(page, settings)
    login.open()
    login.login()
    expect(login.patient_menu).to_be_visible()


@pytest.mark.parametrize("password", ["wrong-password", ""], ids=["wrong", "empty"])
def test_admin_login_rejected(page, settings: Settings, password: str):
    login = LoginPage(page, settings)
    login.open()
    login.login(password=password)
    expect(login.username).to_be_visible()
    expect(login.patient_menu).not_to_be_visible()
