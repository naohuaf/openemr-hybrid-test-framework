"""Fault-injection E2E tests using Playwright page.route() to mock HTTP 500 & timeouts."""

from __future__ import annotations

from decimal import Decimal

import allure
import pytest
from playwright.sync_api import Route, expect

from config.settings import Settings
from db.mysql_client import MySQLClient
from pages.billing_page import BillingPage
from pages.encounter_page import EncounterPage
from pages.fee_sheet_page import FeeSheetPage
from pages.patient_page import PatientPage

pytestmark = [pytest.mark.e2e, pytest.mark.fault, allure.feature("Fault Injection & Resilience")]


@allure.story("Mock Fee Sheet POST 500 Error")
def test_fee_sheet_save_500_prevents_charge_persistence(
    auth_page,
    settings: Settings,
    api_patient_with_encounter: dict,
    db_client: MySQLClient,
):
    """When Fee Sheet save returns HTTP 500, UI shows error and DB stays free of dirty charges."""
    pid = api_patient_with_encounter["pid"]
    encounter_id = api_patient_with_encounter["encounter_id"]

    patient = PatientPage(auth_page)
    patient.select_patient_from_search(api_patient_with_encounter["last_name"])

    encounter = EncounterPage(auth_page, settings)
    encounter.open_existing_visit(api_patient_with_encounter["encounter_reason"])

    fee_sheet = FeeSheetPage(auth_page)
    fee_sheet.open_from_visit(encounter.forms)
    fee_sheet.choose_established_detailed_option()

    def mock_500(route: Route) -> None:
        if route.request.method == "POST":
            route.fulfill(
                status=500,
                content_type="text/html",
                body="<html><body><h1>500 Billing Service Unavailable</h1></body></html>",
            )
        else:
            route.continue_()

    auth_page.route("**/interface/forms/fee_sheet/new.php*", mock_500)
    try:
        with auth_page.expect_response(
            lambda r: "/forms/fee_sheet/new.php" in r.url and r.request.method == "POST"
        ) as resp_info:
            fee_sheet.click_code_picker_ok()
        assert resp_info.value.status == 500
        # UI must not render a saved billing line item when backend returns 500.
        expect(fee_sheet.frame.locator('input[name="bill[0][code]"]')).to_have_count(0)
    finally:
        auth_page.unroute("**/interface/forms/fee_sheet/new.php*", mock_500)

    db_summary = db_client.get_billing_summary(pid, encounter_id)
    assert db_summary.charge_total == Decimal("0.00")
    assert db_summary.billing_rows == []


@allure.story("Mock Payment POST 500 Error")
def test_payment_invoice_500_prevents_ghost_deduction(
    auth_page,
    settings: Settings,
    api_patient_with_encounter: dict,
    db_client: MySQLClient,
):
    """When Generate Invoice POST returns HTTP 500, no receipt appears and DB balance stays 100.00."""
    pid = api_patient_with_encounter["pid"]
    encounter_id = api_patient_with_encounter["encounter_id"]

    patient = PatientPage(auth_page)
    patient.select_patient_from_search(api_patient_with_encounter["last_name"])
    encounter = EncounterPage(auth_page, settings)
    encounter.open_existing_visit(api_patient_with_encounter["encounter_reason"])

    fee_sheet = FeeSheetPage(auth_page)
    fee_sheet.open_from_visit(encounter.forms)
    fee_sheet.add_charge("100.00")

    billing = BillingPage(auth_page)
    billing.open_payment()
    billing.enter_payment("40.00")

    def mock_payment_500(route: Route) -> None:
        if route.request.method == "POST":
            route.fulfill(
                status=500,
                content_type="text/html",
                body="<html><body><div class='alert-danger'>Payment Gateway Error 500</div></body></html>",
            )
        else:
            route.continue_()

    auth_page.route("**/interface/patient_file/front_payment.php*", mock_payment_500)
    try:
        with billing.accept_dialogs():
            with auth_page.expect_response(
                lambda r: "/front_payment.php" in r.url and r.request.method == "POST"
            ) as resp_info:
                billing.click_generate_invoice()
        assert resp_info.value.status == 500
        expect(billing.payment.get_by_text("Payment Gateway Error 500")).to_be_visible()
        expect(billing.payment.get_by_text("Invoice No.", exact=True)).not_to_be_visible()
    finally:
        auth_page.unroute("**/interface/patient_file/front_payment.php*", mock_payment_500)

    db_summary = db_client.get_billing_summary(pid, encounter_id)
    assert db_summary.charge_total == Decimal("100.00")
    assert db_summary.paid_total == Decimal("0.00")
    assert db_summary.balance == Decimal("100.00")


@allure.story("Mock Payment Network Timeout")
def test_payment_invoice_timeout_preserves_balance(
    auth_page,
    settings: Settings,
    api_patient_with_encounter: dict,
    db_client: MySQLClient,
):
    """When Payment POST aborts with network timeout, reopening Payment confirms intact 100.00 balance."""
    pid = api_patient_with_encounter["pid"]
    encounter_id = api_patient_with_encounter["encounter_id"]

    patient = PatientPage(auth_page)
    patient.select_patient_from_search(api_patient_with_encounter["last_name"])
    encounter = EncounterPage(auth_page, settings)
    encounter.open_existing_visit(api_patient_with_encounter["encounter_reason"])

    fee_sheet = FeeSheetPage(auth_page)
    fee_sheet.open_from_visit(encounter.forms)
    fee_sheet.add_charge("100.00")

    billing = BillingPage(auth_page)
    billing.open_payment()
    billing.enter_payment("40.00")

    def mock_timeout(route: Route) -> None:
        if route.request.method == "POST":
            route.abort("timedout")
        else:
            route.continue_()

    auth_page.route("**/interface/patient_file/front_payment.php*", mock_timeout)
    try:
        with billing.accept_dialogs():
            with auth_page.expect_event(
                "requestfailed",
                predicate=lambda req: "/front_payment.php" in req.url and req.method == "POST",
            ) as failed_req:
                billing.click_generate_invoice()
        assert failed_req.value.failure is not None
    finally:
        auth_page.unroute("**/interface/patient_file/front_payment.php*", mock_timeout)

    # Re-open Payment after fault clears: UI & DB must show zero deduction and original 100.00 balance.
    billing.open_payment()
    assert billing.balance_amount() == Decimal("100.00")
    db_summary = db_client.get_billing_summary(pid, encounter_id)
    assert db_summary.paid_total == Decimal("0.00")
    assert db_summary.balance == Decimal("100.00")
