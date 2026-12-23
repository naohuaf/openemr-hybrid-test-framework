"""OAuth2 authentication, negative token, and scope-based authorization (越权) tests."""

from __future__ import annotations

import pytest

from api.auth import OAuth2TokenManager
from api.client import OpenEMRApiClient
from api.patient_service import OpenEMRService
from config.settings import Settings

pytestmark = pytest.mark.api


@pytest.mark.smoke
def test_oauth2_password_grant_success(token_manager: OAuth2TokenManager):
    resp = token_manager.request_token_raw()
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"].lower() == "bearer"
    assert isinstance(body["access_token"], str) and len(body["access_token"]) > 20
    assert int(body["expires_in"]) > 0


def test_oauth2_rejects_wrong_password(token_manager: OAuth2TokenManager):
    resp = token_manager.request_token_raw(password="wrong-password-123")
    assert resp.status_code in (400, 401)
    assert "access_token" not in resp.json()


def test_oauth2_rejects_unknown_client_id(token_manager: OAuth2TokenManager):
    resp = token_manager.request_token_raw(client_id="nonexistent-client-id")
    assert resp.status_code == 401
    assert resp.json().get("error") == "invalid_client"


def test_oauth2_rejects_unsupported_grant_type(token_manager: OAuth2TokenManager):
    resp = token_manager.request_token_raw(grant_type="unsupported_grant")
    assert resp.status_code == 400
    assert resp.json().get("error") == "unsupported_grant_type"


def test_unauthenticated_request_returns_401(openemr_api: OpenEMRService):
    resp = openemr_api.list_patients(auth=False)
    assert resp.status_code == 401


def test_invalid_bearer_token_returns_401(openemr_api: OpenEMRService):
    resp = openemr_api.list_patients(token_override="malformed.jwt.token")
    assert resp.status_code == 401


def test_readonly_scope_cannot_create_patient(
    settings: Settings,
    token_manager: OAuth2TokenManager,
    patient_factory,
):
    """Verify OAuth2 scope enforcement: patient.read token must be blocked from POST /patient."""
    ro_client = OpenEMRApiClient(
        settings=settings,
        token_manager=token_manager,
        scope="openid api:oemr user/patient.read",
    )
    try:
        ro_service = OpenEMRService(ro_client)
        record = patient_factory()
        resp = ro_service.create_patient(
            {
                "fname": record["fname"],
                "lname": record["lname"],
                "DOB": record["DOB"],
                "sex": record["sex"],
            }
        )
        assert resp.status_code in (401, 403)
    finally:
        ro_client.close()


def test_readonly_patient_scope_cannot_access_facility(
    settings: Settings,
    token_manager: OAuth2TokenManager,
):
    """Verify cross-resource scope isolation: patient.read token cannot read /facility."""
    ro_client = OpenEMRApiClient(
        settings=settings,
        token_manager=token_manager,
        scope="openid api:oemr user/patient.read",
    )
    try:
        ro_service = OpenEMRService(ro_client)
        resp = ro_service.list_facilities()
        assert resp.status_code in (401, 403)
    finally:
        ro_client.close()
