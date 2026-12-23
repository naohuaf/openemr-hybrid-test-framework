"""Patient registration UI tests + fast API-seeded batch search verification (reusing storage_state)."""

from __future__ import annotations

import re

import allure
import pytest
from playwright.sync_api import expect

from api.patient_service import OpenEMRService
from db.mysql_client import MySQLClient
from pages.patient_page import PatientPage

pytestmark = [pytest.mark.e2e, allure.feature("Patient Management")]


@allure.story("UI Patient Registration & DB Verification")
def test_create_patient_via_ui_and_verify_db(
    auth_page,
    patient_factory,
    db_client: MySQLClient,
    created_pids: list[int],
):
    record = patient_factory()
    patient = PatientPage(auth_page)
    patient.create_patient(record)
    expect(patient.selected_patient(record["last_name"])).to_be_visible()

    patient.search_by_last_name(record["last_name"])
    expect(patient.search_match(record["last_name"])).to_be_visible()
    patient.close_search_results()

    rows = db_client.get_patients_by_last_name(record["last_name"])
    assert len(rows) == 1
    created_pids.append(int(rows[0]["pid"]))
    assert rows[0]["fname"] == record["first_name"]


@allure.story("Required Field Validation")
def test_missing_required_first_name_is_rejected(auth_page, patient_factory):
    incomplete = patient_factory()
    patient = PatientPage(auth_page)
    patient.try_create_without_first_name(incomplete)
    expect(patient.first_name_field).to_have_class(re.compile("error-border"))
    expect(patient.first_name_field).to_be_empty()
    expect(patient.registration_button).to_be_visible()


@allure.story("API-Seeded Batch Search")
def test_api_seeded_patients_searchable_in_ui(
    auth_page,
    openemr_api: OpenEMRService,
    patient_factory,
    patient_templates,
    created_pids: list[int],
):
    """Replace slow UI bulk creation with millisecond REST API seeding, then verify UI search."""
    seeded = []
    for template in patient_templates:
        record = patient_factory(template)
        resp = openemr_api.create_patient(
            {
                "fname": record["fname"],
                "lname": record["lname"],
                "DOB": record["DOB"],
                "sex": record["sex"],
            }
        )
        assert resp.status_code == 201
        created_pids.append(int(resp.json()["data"]["pid"]))
        seeded.append(record)

    patient = PatientPage(auth_page)
    for record in seeded:
        patient.search_by_last_name(record["last_name"])
        expect(patient.search_match(record["last_name"])).to_be_visible()
        patient.close_search_results()
