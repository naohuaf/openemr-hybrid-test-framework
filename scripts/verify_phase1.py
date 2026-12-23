"""Phase 1 connectivity verification: Web Login + REST API OAuth2 + Direct MySQL."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pymysql
import requests
import urllib3
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
if not os.getenv("PLAYWRIGHT_BROWSERS_PATH") and (ROOT / ".browsers").exists():
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(ROOT / ".browsers")
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def verify_web_login() -> None:
    base_url = os.getenv("OPENEMR_BASE_URL", "http://localhost:8300").rstrip("/")
    site = os.getenv("OPENEMR_SITE", "default")
    username = os.getenv("OPENEMR_ADMIN_USER", "admin")
    password = os.getenv("OPENEMR_ADMIN_PASS", "pass")
    login_url = f"{base_url}/interface/login/login.php?site={site}"

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(ignore_https_errors=True)
        page = context.new_page()
        try:
            page.goto(login_url, wait_until="domcontentloaded", timeout=30000)
            page.locator('input[name="authUser"]').fill(username)
            page.locator('input[name="clearPass"]').fill(password)
            page.locator('form button[type="submit"]').first.click()
            page.get_by_text("Patient", exact=True).first.wait_for(timeout=20000)
            print(f"[PASS] Web UI Login succeeded: {login_url}")
        finally:
            context.close()
            browser.close()


def verify_oauth_and_rest_api() -> None:
    https_url = os.getenv("OPENEMR_HTTPS_URL", "https://localhost:9300").rstrip("/")
    site = os.getenv("OPENEMR_SITE", "default")
    verify_ssl = _env_bool("OPENEMR_VERIFY_SSL", False)
    client_id = os.getenv("OPENEMR_CLIENT_ID", "").strip()
    client_secret = os.getenv("OPENEMR_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        raise RuntimeError(
            "OPENEMR_CLIENT_ID / OPENEMR_CLIENT_SECRET missing. Run scripts/init_openemr_api.py first."
        )

    token_url = f"{https_url}/oauth2/{site}/token"
    token_resp = requests.post(
        token_url,
        data={
            "grant_type": "password",
            "user_role": "users",
            "username": os.getenv("OPENEMR_ADMIN_USER", "admin"),
            "password": os.getenv("OPENEMR_ADMIN_PASS", "pass"),
            "client_id": client_id,
            "client_secret": client_secret,
            "scope": os.getenv(
                "OPENEMR_OAUTH_SCOPES",
                "openid offline_access api:oemr user/patient.read user/patient.write user/encounter.read user/encounter.write user/facility.read",
            ),
        },
        verify=verify_ssl,
        timeout=15,
    )
    if token_resp.status_code != 200:
        raise RuntimeError(
            f"OAuth2 token request failed ({token_resp.status_code}): {token_resp.text}"
        )
    access_token = token_resp.json()["access_token"]

    patient_api_url = f"{https_url}/apis/{site}/api/patient"
    api_resp = requests.get(
        patient_api_url,
        headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
        verify=verify_ssl,
        timeout=15,
    )
    if api_resp.status_code != 200:
        raise RuntimeError(
            f"REST API GET /patient failed ({api_resp.status_code}): {api_resp.text}"
        )
    payload = api_resp.json()
    count = len(payload.get("data", payload)) if isinstance(payload, dict) else len(payload)
    print(f"[PASS] OAuth2 Token + REST API GET /patient succeeded (200, records={count})")


def verify_mysql_direct() -> None:
    conn = pymysql.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "3307")),
        user=os.getenv("DB_USER", "openemr"),
        password=os.getenv("DB_PASSWORD", "openemr"),
        database=os.getenv("DB_NAME", "openemr"),
        charset="utf8mb4",
        connect_timeout=5,
        cursorclass=pymysql.cursors.DictCursor,
    )
    tables = ("patient_data", "form_encounter", "billing", "ar_activity")
    summary = []
    try:
        with conn.cursor() as cur:
            for table in tables:
                cur.execute(f"SELECT COUNT(*) AS cnt FROM `{table}`")
                summary.append(f"{table}={cur.fetchone()['cnt']}")
    finally:
        conn.close()
    print(f"[PASS] MySQL direct query succeeded ({', '.join(summary)})")


def main() -> int:
    load_dotenv(ROOT / ".env")
    started = time.monotonic()
    verify_web_login()
    verify_oauth_and_rest_api()
    verify_mysql_direct()
    elapsed = time.monotonic() - started
    print(f"\nAll 3 Phase 1 checks passed in {elapsed:.2f}s.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
