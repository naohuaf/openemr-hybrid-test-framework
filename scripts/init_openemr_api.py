"""Wait for local OpenEMR + MySQL readiness and bootstrap REST API / OAuth2 client."""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

import pymysql
import requests
import urllib3
from dotenv import load_dotenv, set_key

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _db_connect() -> pymysql.Connection:
    return pymysql.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "3307")),
        user=os.getenv("DB_USER", "openemr"),
        password=os.getenv("DB_PASSWORD", "openemr"),
        database=os.getenv("DB_NAME", "openemr"),
        charset="utf8mb4",
        autocommit=True,
        connect_timeout=5,
        cursorclass=pymysql.cursors.DictCursor,
    )


def wait_for_services(timeout_seconds: int = 600) -> None:
    """Poll MySQL schema readiness and OpenEMR HTTP login page without blind sleeps."""
    base_url = os.getenv("OPENEMR_BASE_URL", "http://localhost:8300").rstrip("/")
    site = os.getenv("OPENEMR_SITE", "default")
    login_url = f"{base_url}/interface/login/login.php?site={site}"
    deadline = time.monotonic() + timeout_seconds
    wait_event = threading.Event()
    last_reason = "initializing"

    while time.monotonic() < deadline:
        try:
            conn = _db_connect()
            try:
                with conn.cursor() as cur:
                    cur.execute("SHOW TABLES LIKE 'globals'")
                    has_globals = cur.fetchone() is not None
                    cur.execute("SHOW TABLES LIKE 'oauth_clients'")
                    has_oauth = cur.fetchone() is not None
                    if not (has_globals and has_oauth):
                        last_reason = "waiting for OpenEMR schema initialization"
                        wait_event.wait(3.0)
                        continue
            finally:
                conn.close()

            resp = requests.get(login_url, timeout=5)
            if resp.status_code == 200 and 'name="authUser"' in resp.text:
                print(f"[OK] OpenEMR and MySQL are ready: {login_url}")
                return
            last_reason = f"HTTP {resp.status_code} on {login_url}"
        except Exception as exc:  # noqa: BLE001
            last_reason = f"{type(exc).__name__}: {exc}"

        wait_event.wait(3.0)

    raise TimeoutError(
        f"OpenEMR did not become ready within {timeout_seconds}s (last status: {last_reason})"
    )


def enable_openemr_rest_api() -> None:
    """Enable Standard REST API and OAuth2 Password Grant in OpenEMR globals table."""
    https_url = os.getenv("OPENEMR_HTTPS_URL", "https://localhost:9300").rstrip("/")
    settings = {
        "rest_api": "1",
        "rest_fhir_api": "1",
        "oauth_password_grant": "3",
        "site_addr_oath": https_url,
        # Allow Playwright storage_state contexts to reload main.php without invalidating token_main.
        "prevent_browser_refresh": "0",
    }
    conn = _db_connect()
    try:
        with conn.cursor() as cur:
            for key, value in settings.items():
                cur.execute(
                    "SELECT COUNT(*) AS cnt FROM globals WHERE gl_name = %s", (key,)
                )
                if cur.fetchone()["cnt"] > 0:
                    cur.execute(
                        "UPDATE globals SET gl_value = %s WHERE gl_name = %s",
                        (value, key),
                    )
                else:
                    cur.execute(
                        "INSERT INTO globals (gl_name, gl_index, gl_value) VALUES (%s, 0, %s)",
                        (key, value),
                    )
            cur.execute("SELECT COUNT(*) AS cnt FROM product_registration")
            if cur.fetchone()["cnt"] == 0:
                cur.execute(
                    "INSERT INTO product_registration (email, opt_out) VALUES (NULL, 1)"
                )
        print("[OK] Enabled OpenEMR REST API, OAuth2 Password Grant, and dismissed first-run registration modal.")
    finally:
        conn.close()


def _can_fetch_token(client_id: str, client_secret: str) -> bool:
    if not client_id or not client_secret:
        return False
    https_url = os.getenv("OPENEMR_HTTPS_URL", "https://localhost:9300").rstrip("/")
    site = os.getenv("OPENEMR_SITE", "default")
    verify_ssl = _env_bool("OPENEMR_VERIFY_SSL", False)
    token_url = f"{https_url}/oauth2/{site}/token"
    payload = {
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
    }
    try:
        resp = requests.post(token_url, data=payload, verify=verify_ssl, timeout=15)
        return resp.status_code == 200 and "access_token" in resp.json()
    except Exception:  # noqa: BLE001
        return False


def ensure_oauth_client() -> tuple[str, str]:
    """Reuse an existing working OAuth2 client or dynamically register and enable one."""
    existing_id = os.getenv("OPENEMR_CLIENT_ID", "").strip()
    existing_secret = os.getenv("OPENEMR_CLIENT_SECRET", "").strip()
    if _can_fetch_token(existing_id, existing_secret):
        print(f"[OK] Reusing existing OAuth2 client: {existing_id}")
        return existing_id, existing_secret

    https_url = os.getenv("OPENEMR_HTTPS_URL", "https://localhost:9300").rstrip("/")
    site = os.getenv("OPENEMR_SITE", "default")
    verify_ssl = _env_bool("OPENEMR_VERIFY_SSL", False)
    reg_url = f"{https_url}/oauth2/{site}/registration"
    scopes = os.getenv(
        "OPENEMR_OAUTH_SCOPES",
        "openid offline_access api:oemr user/patient.read user/patient.write user/encounter.read user/encounter.write user/facility.read",
    )

    body = {
        "application_type": "private",
        "redirect_uris": [f"{https_url}/callback"],
        "client_name": "openemr-automation-suite",
        "token_endpoint_auth_method": "client_secret_post",
        "contacts": ["sdet@example.local"],
        "scope": scopes,
    }
    resp = requests.post(reg_url, json=body, verify=verify_ssl, timeout=20)
    if resp.status_code not in (200, 201):
        raise RuntimeError(
            f"OAuth2 dynamic registration failed ({resp.status_code}): {resp.text}"
        )

    data = resp.json()
    client_id = data["client_id"]
    client_secret = data["client_secret"]

    # Enable private client directly in DB to avoid manual Admin UI approval clicks.
    conn = _db_connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE oauth_clients SET is_enabled = 1 WHERE client_id = %s",
                (client_id,),
            )
    finally:
        conn.close()

    if ENV_FILE.exists():
        set_key(str(ENV_FILE), "OPENEMR_CLIENT_ID", client_id)
        set_key(str(ENV_FILE), "OPENEMR_CLIENT_SECRET", client_secret)
        print(f"[OK] Registered and enabled OAuth2 client (saved to .env): {client_id}")
    else:
        print(f"[OK] Registered and enabled OAuth2 client: {client_id}")
    return client_id, client_secret


def main() -> int:
    load_dotenv(ENV_FILE)
    timeout = int(os.getenv("OPENEMR_BOOT_TIMEOUT", "600"))
    wait_for_services(timeout_seconds=timeout)
    enable_openemr_rest_api()
    client_id, client_secret = ensure_oauth_client()
    if not _can_fetch_token(client_id, client_secret):
        raise RuntimeError("OAuth2 client enabled, but token acquisition still failed.")
    print("[OK] Phase 1 bootstrap completed: OpenEMR Web + REST API OAuth2 + MySQL ready.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
