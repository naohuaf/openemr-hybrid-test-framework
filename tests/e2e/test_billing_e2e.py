"""Core E2E billing flow with three-way consistency: UI + Network Response + MySQL DB."""

from __future__ import annotations

from decimal import Decimal

import allure
import pytest
from playwright.sync_api import expect

from config.settings import Settings
from db.mysql_client import MySQLClient
from pages.billing_page import BillingPage
from pages.encounter_page import EncounterPage
from pages.fee_sheet_page import FeeSheetPage
from pages.patient_page import PatientPage

pytestmark = [pytest.mark.e2e, allure.feature("Billing & Payment")]


@pytest.mark.smoke
@allure.story("Three-Way Consistency: API Seed -> UI Charge & Pay -> DB Balance")
def test_patient_visit_charge_invoice_and_payment_three_way_consistency(
    auth_page,
    settings: Settings,
    api_patient_with_encounter: dict,
    db_client: MySQLClient,
):
    """API seeds patient & encounter -> UI Fee Sheet & Payment + expect_response -> DB balance audit."""
    pid = api_patient_with_encounter["pid"]
    encounter_id = api_patient_with_encounter["encounter_id"]

    with allure.step("Verify API-seeded encounter exists in MySQL"):
        assert db_client.get_encounter(pid, encounter_id) is not None

    with allure.step("Select API-seeded patient and open encounter in UI"):
        patient = PatientPage(auth_page)
        patient.select_patient_from_search(api_patient_with_encounter["last_name"])
        expect(patient.selected_patient(api_patient_with_encounter["last_name"])).to_be_visible()

        encounter = EncounterPage(auth_page, settings)
        encounter.open_existing_visit(api_patient_with_encounter["encounter_reason"])
        expect(encounter.visit_summary).to_be_visible()

    with allure.step("Add CPT4 99213 charge (100.00) and verify HTTP response + DB billing"):
        fee_sheet = FeeSheetPage(auth_page)
        fee_sheet.open_from_visit(encounter.forms)
        charge_resp = fee_sheet.add_charge("100.00")
        assert charge_resp.status == 200
        assert "99213" in charge_resp.text()
        expect(fee_sheet.code).to_have_value("99213")
        expect(fee_sheet.price).to_have_value("100")

        pre_pay_db = db_client.get_billing_summary(pid, encounter_id)
        assert pre_pay_db.charge_total == Decimal("100.00")
        assert pre_pay_db.paid_total == Decimal("0.00")
        assert pre_pay_db.balance == Decimal("100.00")
        assert any(r["code"] == "99213" for r in pre_pay_db.billing_rows)

    with allure.step("Record cash payment (40.00), generate invoice, and intercept response"):
        billing = BillingPage(auth_page)
        billing.open_payment()
        expect(billing.charge).to_have_text("100.00")
        assert billing.balance_amount() == Decimal("100.00")

        billing.enter_payment("40.00")
        payment_resp = billing.generate_invoice()
        assert payment_resp.status == 200
        assert "Invoice No." in payment_resp.text()
        expect(billing.invoice_number).to_be_visible()

    with allure.step("Verify final UI balance (60.00) matches MySQL billing minus ar_activity"):
        billing.open_payment()
        ui_balance = billing.balance_amount()
        assert ui_balance == Decimal("60.00")

        post_pay_db = db_client.get_billing_summary(pid, encounter_id)
        assert post_pay_db.charge_total == Decimal("100.00")
        assert post_pay_db.paid_total == Decimal("40.00")
        assert post_pay_db.balance == Decimal("60.00")
        assert ui_balance == post_pay_db.balance
