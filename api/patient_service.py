"""Domain API service encapsulating OpenEMR Patient, Encounter, and Facility endpoints."""

from __future__ import annotations

from typing import Any

import requests

from api.client import OpenEMRApiClient


class OpenEMRService:
    """Business-oriented API service built on OpenEMRApiClient."""

    def __init__(self, client: OpenEMRApiClient):
        self.client = client

    # --- Facilities ---
    def list_facilities(self, **kwargs: Any) -> requests.Response:
        return self.client.request("GET", "/facility", **kwargs)

    # --- Patients ---
    def create_patient(self, payload: dict[str, Any], **kwargs: Any) -> requests.Response:
        return self.client.request("POST", "/patient", json=payload, **kwargs)

    def get_patient(self, patient_uuid: str, **kwargs: Any) -> requests.Response:
        return self.client.request("GET", f"/patient/{patient_uuid}", **kwargs)

    def list_patients(
        self, params: dict[str, Any] | None = None, **kwargs: Any
    ) -> requests.Response:
        return self.client.request("GET", "/patient", params=params, **kwargs)

    def update_patient(
        self, patient_uuid: str, payload: dict[str, Any], **kwargs: Any
    ) -> requests.Response:
        return self.client.request("PUT", f"/patient/{patient_uuid}", json=payload, **kwargs)

    # --- Encounters ---
    def create_encounter(
        self, patient_uuid: str, payload: dict[str, Any], **kwargs: Any
    ) -> requests.Response:
        return self.client.request(
            "POST", f"/patient/{patient_uuid}/encounter", json=payload, **kwargs
        )

    def list_encounters(self, patient_uuid: str, **kwargs: Any) -> requests.Response:
        return self.client.request("GET", f"/patient/{patient_uuid}/encounter", **kwargs)

    def get_encounter(
        self, patient_uuid: str, encounter_uuid: str, **kwargs: Any
    ) -> requests.Response:
        return self.client.request(
            "GET", f"/patient/{patient_uuid}/encounter/{encounter_uuid}", **kwargs
        )

    def update_encounter(
        self,
        patient_uuid: str,
        encounter_uuid: str,
        payload: dict[str, Any],
        **kwargs: Any,
    ) -> requests.Response:
        return self.client.request(
            "PUT",
            f"/patient/{patient_uuid}/encounter/{encounter_uuid}",
            json=payload,
            **kwargs,
        )
