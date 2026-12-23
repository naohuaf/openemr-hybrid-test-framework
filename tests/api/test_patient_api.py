"""Patient REST API CRUD, required-field validation, boundary, idempotency, and error tests."""

from __future__ import annotations

import pytest

from api.client import OpenEMRApiClient
from api.patient_service import OpenEMRService
from db.mysql_client import MySQLClient

pytestmark = pytest.mark.api


@pytest.mark.smoke
def test_create_patient_persists_to_db(
    openemr_api: OpenEMRService,
    db_client: MySQLClient,
    patient_factory,
    created_pids: list[int],
):
    record = patient_factory()
    resp = openemr_api.create_patient(
        {
            "fname": record["fname"],
            "lname": record["lname"],
            "DOB": record["DOB"],
            "sex": record["sex"],
        }
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["validationErrors"] == []
    pid = int(body["data"]["pid"])
    created_pids.append(pid)

    row = db_client.get_patient_by_pid(pid)
    assert row is not None
    assert row["fname"] == record["fname"]
    assert row["lname"] == record["lname"]
    assert str(row["DOB"]) == record["DOB"]
    assert row["sex"] == record["sex"]


def test_get_patient_by_uuid_returns_matching_fields(
    openemr_api: OpenEMRService,
    api_patient: dict,
):
    resp = openemr_api.get_patient(api_patient["uuid"])
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["uuid"] == api_patient["uuid"]
    assert data["fname"] == api_patient["fname"]
    assert data["lname"] == api_patient["lname"]
    assert data["DOB"] == api_patient["DOB"]


def test_list_patients_filtered_by_last_name(
    openemr_api: OpenEMRService,
    api_patient: dict,
):
    resp = openemr_api.list_patients(params={"lname": api_patient["lname"]})
    assert resp.status_code == 200
    items = resp.json()["data"]
    assert len(items) == 1
    assert items[0]["uuid"] == api_patient["uuid"]


def test_update_patient_syncs_to_db(
    openemr_api: OpenEMRService,
    db_client: MySQLClient,
    api_patient: dict,
):
    resp = openemr_api.update_patient(
        api_patient["uuid"],
        {
            "fname": api_patient["fname"],
            "lname": api_patient["lname"],
            "DOB": api_patient["DOB"],
            "sex": api_patient["sex"],
            "city": "Shanghai",
            "phone_cell": "13800138000",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["city"] == "Shanghai"

    row = db_client.get_patient_by_pid(api_patient["pid"])
    assert row is not None
    assert row["city"] == "Shanghai"
    assert row["phone_cell"] == "13800138000"


@pytest.mark.parametrize("missing_field", ["fname", "lname", "DOB", "sex"])
def test_create_patient_missing_required_field_returns_400(
    openemr_api: OpenEMRService,
    patient_factory,
    missing_field: str,
):
    record = patient_factory()
    payload = {
        "fname": record["fname"],
        "lname": record["lname"],
        "DOB": record["DOB"],
        "sex": record["sex"],
    }
    payload.pop(missing_field)
    resp = openemr_api.create_patient(payload)
    assert resp.status_code == 400
    assert missing_field in resp.json()["validationErrors"]


def test_create_patient_empty_payload_returns_400(openemr_api: OpenEMRService):
    resp = openemr_api.create_patient({})
    assert resp.status_code == 400
    errors = resp.json()["validationErrors"]
    assert {"fname", "lname", "DOB", "sex"}.issubset(errors.keys())


def test_create_patient_invalid_dob_format_returns_400(
    openemr_api: OpenEMRService,
    patient_factory,
):
    record = patient_factory()
    resp = openemr_api.create_patient(
        {
            "fname": record["fname"],
            "lname": record["lname"],
            "DOB": "1991/99/99",
            "sex": record["sex"],
        }
    )
    assert resp.status_code == 400
    assert "DOB" in resp.json()["validationErrors"]


def test_create_patient_with_hyphenated_special_name(
    openemr_api: OpenEMRService,
    patient_factory,
    created_pids: list[int],
):
    record = patient_factory({"first_name": "Anne-Marie", "last_name": "O'Connor", "dob": "1985-11-30", "sex": "Female"})
    resp = openemr_api.create_patient(
        {
            "fname": record["fname"],
            "lname": record["lname"],
            "DOB": record["DOB"],
            "sex": record["sex"],
        }
    )
    assert resp.status_code == 201
    data = resp.json()["data"]
    created_pids.append(int(data["pid"]))

    fetched = openemr_api.get_patient(data["uuid"])
    assert fetched.status_code == 200
    assert fetched.json()["data"]["fname"] == record["fname"]
    assert fetched.json()["data"]["lname"] == record["lname"]


def test_put_patient_is_idempotent(
    openemr_api: OpenEMRService,
    db_client: MySQLClient,
    api_patient: dict,
):
    payload = {
        "fname": api_patient["fname"],
        "lname": api_patient["lname"],
        "DOB": api_patient["DOB"],
        "sex": api_patient["sex"],
        "city": "Hangzhou",
    }
    first = openemr_api.update_patient(api_patient["uuid"], payload)
    second = openemr_api.update_patient(api_patient["uuid"], payload)
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["data"]["city"] == second.json()["data"]["city"] == "Hangzhou"
    assert len(db_client.get_patients_by_last_name(api_patient["lname"])) == 1


def test_get_nonexistent_patient_uuid_returns_400(openemr_api: OpenEMRService):
    resp = openemr_api.get_patient("00000000-0000-0000-0000-000000000000")
    assert resp.status_code == 400
    assert "uuid" in resp.json()["validationErrors"]


def test_update_nonexistent_patient_uuid_returns_400(
    openemr_api: OpenEMRService,
    patient_factory,
):
    record = patient_factory()
    resp = openemr_api.update_patient(
        "00000000-0000-0000-0000-000000000000",
        {
            "fname": record["fname"],
            "lname": record["lname"],
            "DOB": record["DOB"],
            "sex": record["sex"],
        },
    )
    assert resp.status_code == 400


def test_unknown_api_endpoint_returns_404(api_client: OpenEMRApiClient):
    resp = api_client.request("GET", "/nonexistent_resource_endpoint")
    assert resp.status_code == 404
