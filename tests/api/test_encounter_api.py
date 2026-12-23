"""Facility & Encounter REST API CRUD, DB verification, validation, and scope tests."""

from __future__ import annotations

import pytest

from api.auth import OAuth2TokenManager
from api.client import OpenEMRApiClient
from api.patient_service import OpenEMRService
from config.settings import Settings
from db.mysql_client import MySQLClient
from utils.data_factory import build_encounter_payload

pytestmark = pytest.mark.api


@pytest.mark.smoke
def test_list_facilities_contains_default_clinic(
    openemr_api: OpenEMRService,
    settings: Settings,
):
    resp = openemr_api.list_facilities()
    assert resp.status_code == 200
    facilities = resp.json()["data"]
    assert any(f["name"] == settings.facility_name for f in facilities)


def test_create_encounter_persists_to_db(
    openemr_api: OpenEMRService,
    db_client: MySQLClient,
    api_patient: dict,
    settings: Settings,
):
    payload = build_encounter_payload(
        facility_id=settings.facility_id,
        reason="Annual physical checkup",
    )
    resp = openemr_api.create_encounter(api_patient["uuid"], payload)
    assert resp.status_code == 201
    enc_id = int(resp.json()["data"]["encounter"])

    row = db_client.get_encounter(api_patient["pid"], enc_id)
    assert row is not None
    assert row["reason"] == "Annual physical checkup"
    assert str(row["facility_id"]) == str(settings.facility_id)


def test_list_patient_encounters_includes_created_visit(
    openemr_api: OpenEMRService,
    api_patient_with_encounter: dict,
):
    resp = openemr_api.list_encounters(api_patient_with_encounter["uuid"])
    assert resp.status_code == 200
    encounters = resp.json()["data"]
    assert any(
        int(item["eid"]) == api_patient_with_encounter["encounter_id"]
        for item in encounters
    )


def test_get_single_encounter_by_uuid(
    openemr_api: OpenEMRService,
    api_patient_with_encounter: dict,
):
    resp = openemr_api.get_encounter(
        api_patient_with_encounter["uuid"],
        api_patient_with_encounter["encounter_uuid"],
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert int(data["eid"]) == api_patient_with_encounter["encounter_id"]
    assert data["reason"] == api_patient_with_encounter["encounter_reason"]


def test_update_encounter_reason_syncs_to_db(
    openemr_api: OpenEMRService,
    db_client: MySQLClient,
    api_patient_with_encounter: dict,
    settings: Settings,
):
    updated_reason = "Follow-up lab review"
    payload = {
        **build_encounter_payload(
            facility_id=settings.facility_id,
            reason=updated_reason,
        ),
        "user": settings.admin_user,
        "group": "Default",
    }
    resp = openemr_api.update_encounter(
        api_patient_with_encounter["uuid"],
        api_patient_with_encounter["encounter_uuid"],
        payload,
    )
    assert resp.status_code == 200

    row = db_client.get_encounter(
        api_patient_with_encounter["pid"],
        api_patient_with_encounter["encounter_id"],
    )
    assert row is not None
    assert row["reason"] == updated_reason


def test_multiple_encounters_for_same_patient_have_distinct_ids(
    openemr_api: OpenEMRService,
    db_client: MySQLClient,
    api_patient: dict,
    settings: Settings,
):
    first = openemr_api.create_encounter(
        api_patient["uuid"],
        build_encounter_payload(facility_id=settings.facility_id, reason="Visit #1"),
    )
    second = openemr_api.create_encounter(
        api_patient["uuid"],
        build_encounter_payload(facility_id=settings.facility_id, reason="Visit #2"),
    )
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["data"]["encounter"] != second.json()["data"]["encounter"]
    assert len(db_client.get_encounters_by_pid(api_patient["pid"])) == 2


def test_create_encounter_missing_required_fields_returns_400(
    openemr_api: OpenEMRService,
    api_patient: dict,
):
    resp = openemr_api.create_encounter(
        api_patient["uuid"],
        {"reason": "Missing class_code and pc_catid"},
    )
    assert resp.status_code == 400
    errors = resp.json()["validationErrors"]
    assert "class_code" in errors
    assert "pc_catid" in errors


def test_create_encounter_for_invalid_patient_uuid_returns_400(
    openemr_api: OpenEMRService,
    settings: Settings,
):
    resp = openemr_api.create_encounter(
        "00000000-0000-0000-0000-000000000000",
        build_encounter_payload(facility_id=settings.facility_id),
    )
    assert resp.status_code == 400
    assert "puuid" in resp.json()["validationErrors"]


def test_readonly_patient_scope_cannot_create_encounter(
    settings: Settings,
    token_manager: OAuth2TokenManager,
    api_patient: dict,
):
    """Verify scope isolation: patient.read token cannot POST encounter."""
    ro_client = OpenEMRApiClient(
        settings=settings,
        token_manager=token_manager,
        scope="openid api:oemr user/patient.read",
    )
    try:
        ro_service = OpenEMRService(ro_client)
        resp = ro_service.create_encounter(
            api_patient["uuid"],
            build_encounter_payload(facility_id=settings.facility_id),
        )
        assert resp.status_code in (401, 403)
    finally:
        ro_client.close()
