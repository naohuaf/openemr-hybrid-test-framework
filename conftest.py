"""Root Pytest fixtures: per-worker storage_state reuse, API seeding, DB cleanup, and Allure observability."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable, Iterator

import allure
import pytest
from playwright.sync_api import Browser, Page

from api.auth import OAuth2TokenManager
from api.client import OpenEMRApiClient
from api.patient_service import OpenEMRService
from config.settings import Settings, get_settings
from db.mysql_client import MySQLClient
from pages.login_page import LoginPage
from utils.ai_triage import triage_failure
from utils.data_factory import (
    build_encounter_payload,
    build_patient_record,
    load_patient_templates,
)

ROOT = Path(__file__).resolve().parent
STORAGE_DIR = ROOT / "storage_state"
TRACES_DIR = ROOT / "traces"
SCREENSHOTS_DIR = ROOT / "screenshots"


def _safe_filename(nodeid: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", nodeid)


def _attach_api_logs(api_client: OpenEMRApiClient) -> None:
    if api_client.recent_logs:
        payload = json.dumps(list(api_client.recent_logs), ensure_ascii=False, indent=2)
        allure.attach(
            payload,
            name="recent-api-logs",
            attachment_type=allure.attachment_type.JSON,
        )


def _attach_ai_triage(
    nodeid: str,
    traceback_text: str,
    trace_path: Path | None,
    api_client: OpenEMRApiClient,
) -> None:
    result = triage_failure(
        test_name=nodeid,
        traceback_text=traceback_text,
        trace_path=trace_path,
        api_logs=list(api_client.recent_logs),
    )
    if result is not None:
        allure.attach(
            result.to_markdown(),
            name="ai-failure-triage",
            attachment_type=allure.attachment_type.MARKDOWN,
        )


def _attach_browser_failure_artifacts(
    nodeid: str,
    page: Page,
    api_client: OpenEMRApiClient,
    traceback_text: str = "",
) -> None:
    safe_name = _safe_filename(nodeid)
    SCREENSHOTS_DIR.mkdir(exist_ok=True)
    TRACES_DIR.mkdir(exist_ok=True)

    screenshot_path = SCREENSHOTS_DIR / f"{safe_name}.png"
    try:
        png_bytes = page.screenshot(path=str(screenshot_path), full_page=True)
        allure.attach(
            png_bytes,
            name="failure-screenshot",
            attachment_type=allure.attachment_type.PNG,
        )
    except Exception:  # noqa: BLE001
        pass

    trace_path = TRACES_DIR / f"{safe_name}.zip"
    saved_trace: Path | None = None
    try:
        page.context.tracing.stop(path=str(trace_path))
        saved_trace = trace_path
        allure.attach.file(
            str(trace_path),
            name="playwright-trace.zip",
            extension="zip",
        )
    except Exception:  # noqa: BLE001
        pass

    _attach_api_logs(api_client)
    _attach_ai_triage(nodeid, traceback_text, saved_trace, api_client)


@pytest.fixture(scope="session")
def settings() -> Settings:
    return get_settings()


@pytest.fixture(scope="session")
def session_worker_id(request: pytest.FixtureRequest) -> str:
    return getattr(request.config, "workerinput", {}).get("workerid", "master")


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args: dict[str, Any]) -> dict[str, Any]:
    return {
        **browser_context_args,
        "ignore_https_errors": True,
        "reduced_motion": "reduce",
        "viewport": {"width": 1440, "height": 900},
    }


@pytest.fixture(scope="session")
def auth_state(
    browser: Browser,
    settings: Settings,
    session_worker_id: str,
    browser_context_args: dict[str, Any],
) -> dict[str, str]:
    """Login once per xdist worker and persist Playwright storage_state for session reuse.

    OpenEMR stores the active patient (pid) and encounter in server-side PHP $_SESSION.
    Isolating storage_state per worker prevents cross-worker PHP session collisions
    while eliminating repeated login flows inside each worker.
    """
    STORAGE_DIR.mkdir(exist_ok=True)
    state_path = STORAGE_DIR / f"auth_{session_worker_id}.json"
    context = browser.new_context(**browser_context_args)
    page = context.new_page()
    try:
        login = LoginPage(page, settings)
        login.open()
        login.login()
        login.patient_menu.wait_for(timeout=20000)
        main_url = page.url
        context.storage_state(path=str(state_path))
    finally:
        context.close()
    return {"storage_state": str(state_path), "main_url": main_url}


@pytest.fixture
def auth_page(
    request: pytest.FixtureRequest,
    browser: Browser,
    auth_state: dict[str, str],
    browser_context_args: dict[str, Any],
    api_client: OpenEMRApiClient,
) -> Iterator[Page]:
    """Yield an already-authenticated Playwright Page with automatic failure tracing."""
    context = browser.new_context(
        **browser_context_args,
        storage_state=auth_state["storage_state"],
    )
    context.tracing.start(screenshots=True, snapshots=True, sources=True)
    page = context.new_page()
    page.goto(auth_state["main_url"], wait_until="domcontentloaded")
    page.get_by_text("Patient", exact=True).first.wait_for(timeout=15000)
    try:
        yield page
    finally:
        rep_call = getattr(request.node, "rep_call", None)
        if rep_call is not None and rep_call.failed:
            _attach_browser_failure_artifacts(
                request.node.nodeid,
                page,
                api_client,
                traceback_text=str(rep_call.longrepr),
            )
        else:
            try:
                context.tracing.stop()
            except Exception:  # noqa: BLE001
                pass
        context.close()


@pytest.fixture(autouse=True)
def _trace_unauthenticated_page(
    request: pytest.FixtureRequest,
    api_client: OpenEMRApiClient,
) -> Iterator[None]:
    """Enable Playwright Trace + Allure failure artifacts for tests using raw `page`."""
    if "page" not in request.fixturenames:
        yield
        return

    page: Page = request.getfixturevalue("page")
    page.context.tracing.start(screenshots=True, snapshots=True, sources=True)
    try:
        yield
    finally:
        rep_call = getattr(request.node, "rep_call", None)
        if rep_call is not None and rep_call.failed:
            _attach_browser_failure_artifacts(
                request.node.nodeid,
                page,
                api_client,
                traceback_text=str(rep_call.longrepr),
            )
        else:
            try:
                page.context.tracing.stop()
            except Exception:  # noqa: BLE001
                pass


@pytest.fixture(scope="session")
def token_manager(settings: Settings) -> OAuth2TokenManager:
    return OAuth2TokenManager(settings)


@pytest.fixture(scope="session")
def api_client(
    settings: Settings, token_manager: OAuth2TokenManager
) -> Iterator[OpenEMRApiClient]:
    client = OpenEMRApiClient(settings=settings, token_manager=token_manager)
    yield client
    client.close()


@pytest.fixture(scope="session")
def openemr_api(api_client: OpenEMRApiClient) -> OpenEMRService:
    return OpenEMRService(api_client)


@pytest.fixture(scope="session")
def db_client(settings: Settings) -> MySQLClient:
    return MySQLClient(settings)


@pytest.fixture
def current_worker_id(session_worker_id: str) -> str:
    return session_worker_id


@pytest.fixture
def patient_factory(current_worker_id: str) -> Callable[..., dict[str, str]]:
    def make(template: dict[str, Any] | None = None) -> dict[str, str]:
        return build_patient_record(template=template, worker_id=current_worker_id)

    return make


@pytest.fixture(scope="session")
def patient_templates() -> list[dict[str, str]]:
    return load_patient_templates()


@pytest.fixture
def created_pids(db_client: MySQLClient) -> Iterator[list[int]]:
    """Track created patient PIDs and clean up all related DB rows on teardown."""
    pids: list[int] = []
    yield pids
    for pid in reversed(pids):
        db_client.cleanup_patient(pid)


@pytest.fixture
def api_patient(
    openemr_api: OpenEMRService,
    patient_factory: Callable[..., dict[str, str]],
    created_pids: list[int],
) -> dict[str, Any]:
    """Create a fresh synthetic patient via REST API in milliseconds and clean up on teardown."""
    record = patient_factory()
    resp = openemr_api.create_patient(
        {
            "fname": record["fname"],
            "lname": record["lname"],
            "DOB": record["DOB"],
            "sex": record["sex"],
        }
    )
    assert resp.status_code == 201, f"API patient creation failed: {resp.status_code} {resp.text}"
    data = resp.json()["data"]
    pid = int(data["pid"])
    created_pids.append(pid)
    return {**record, "pid": pid, "uuid": data["uuid"]}


@pytest.fixture
def api_patient_with_encounter(
    api_patient: dict[str, Any],
    openemr_api: OpenEMRService,
    settings: Settings,
) -> dict[str, Any]:
    """Create both a synthetic patient and an Office Visit encounter via REST API."""
    reason = f"API seeded visit {api_patient['last_name']}"
    payload = build_encounter_payload(
        facility_id=settings.facility_id,
        reason=reason,
    )
    resp = openemr_api.create_encounter(api_patient["uuid"], payload)
    assert (
        resp.status_code == 201
    ), f"API encounter creation failed: {resp.status_code} {resp.text}"
    enc_data = resp.json()["data"]
    return {
        **api_patient,
        "encounter_id": int(enc_data["encounter"]),
        "encounter_uuid": enc_data["uuid"],
        "encounter_reason": reason,
    }


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[Any]):
    outcome = yield
    report = outcome.get_result()
    setattr(item, f"rep_{report.when}", report)

    # Pure API test failures attach recent API exchange logs and optional AI triage.
    if (
        report.when == "call"
        and report.failed
        and "auth_page" not in item.funcargs
        and "page" not in item.funcargs
        and "api_client" in item.funcargs
    ):
        client = item.funcargs["api_client"]
        _attach_api_logs(client)
        _attach_ai_triage(item.nodeid, str(report.longrepr), None, client)
