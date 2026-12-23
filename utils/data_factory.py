"""Worker-aware synthetic test data generators for parallel-safe execution."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

ROOT_DIR = Path(__file__).resolve().parent.parent


def unique_suffix(worker_id: str = "master") -> str:
    """Return a compact, collision-free token tagged with the xdist worker id."""
    tag = (worker_id or "master").replace("-", "")
    ts = datetime.now(timezone.utc).strftime("%H%M%S")
    return f"{tag}{ts}{uuid4().hex[:6]}"


def build_patient_record(
    template: dict[str, Any] | None = None,
    worker_id: str = "master",
) -> dict[str, str]:
    """Build a synthetic patient record compatible with both UI forms and REST API."""
    base = dict(
        template
        or {
            "first_name": "Avery",
            "last_name": "Example",
            "dob": "1991-02-14",
            "sex": "Female",
        }
    )
    suffix = unique_suffix(worker_id)
    first_name = f"{base['first_name']}{suffix[-6:]}"
    last_name = f"{base['last_name']}{suffix}"
    return {
        "first_name": first_name,
        "last_name": last_name,
        "dob": base["dob"],
        "sex": base["sex"],
        # REST API field names
        "fname": first_name,
        "lname": last_name,
        "DOB": base["dob"],
    }


def build_encounter_payload(
    *,
    facility_id: str = "3",
    reason: str = "Automated API visit",
    visit_date: str | None = None,
    class_code: str = "AMB",
    pc_catid: str = "9",
) -> dict[str, str]:
    """Build an OpenEMR REST API encounter payload."""
    date_str = visit_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return {
        "class_code": class_code,
        "date": date_str,
        "reason": reason,
        "facility_id": str(facility_id),
        "billing_facility": str(facility_id),
        "pc_catid": str(pc_catid),
    }


def load_patient_templates(path: Path | None = None) -> list[dict[str, str]]:
    target = path or (ROOT_DIR / "data" / "patients.json")
    return json.loads(target.read_text(encoding="utf-8"))
