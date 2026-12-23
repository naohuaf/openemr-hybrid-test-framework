"""Centralized environment-driven configuration for Web, API, DB, and AI triage."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

# Auto-detect project-local Playwright browser cache if PLAYWRIGHT_BROWSERS_PATH is unset.
if not os.getenv("PLAYWRIGHT_BROWSERS_PATH") and (ROOT_DIR / ".browsers").exists():
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(ROOT_DIR / ".browsers")


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    # OpenEMR Web & API
    base_url: str
    https_url: str
    site: str
    admin_user: str
    admin_pass: str
    verify_ssl: bool
    facility_id: str
    facility_name: str

    # OAuth2
    client_id: str
    client_secret: str
    oauth_scopes: str

    # MySQL / MariaDB
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str

    # Optional Phase 4 integrations
    openai_base_url: str
    openai_api_key: str
    openai_model: str
    webhook_url: str

    @property
    def login_url(self) -> str:
        return f"{self.base_url.rstrip('/')}/interface/login/login.php?site={self.site}"

    @property
    def oauth_token_url(self) -> str:
        return f"{self.https_url.rstrip('/')}/oauth2/{self.site}/token"

    @property
    def api_base_url(self) -> str:
        return f"{self.https_url.rstrip('/')}/apis/{self.site}/api"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        base_url=os.getenv("OPENEMR_BASE_URL", "http://localhost:8300").rstrip("/"),
        https_url=os.getenv("OPENEMR_HTTPS_URL", "https://localhost:9300").rstrip("/"),
        site=os.getenv("OPENEMR_SITE", "default"),
        admin_user=os.getenv("OPENEMR_ADMIN_USER", "admin"),
        admin_pass=os.getenv("OPENEMR_ADMIN_PASS", "pass"),
        verify_ssl=_env_bool("OPENEMR_VERIFY_SSL", False),
        facility_id=os.getenv("OPENEMR_FACILITY_ID", "3"),
        facility_name=os.getenv("OPENEMR_FACILITY_NAME", "Your Clinic Name Here"),
        client_id=os.getenv("OPENEMR_CLIENT_ID", "").strip(),
        client_secret=os.getenv("OPENEMR_CLIENT_SECRET", "").strip(),
        oauth_scopes=os.getenv(
            "OPENEMR_OAUTH_SCOPES",
            "openid offline_access api:oemr user/patient.read user/patient.write "
            "user/encounter.read user/encounter.write user/facility.read",
        ),
        db_host=os.getenv("DB_HOST", "127.0.0.1"),
        db_port=int(os.getenv("DB_PORT", "3307")),
        db_name=os.getenv("DB_NAME", "openemr"),
        db_user=os.getenv("DB_USER", "openemr"),
        db_password=os.getenv("DB_PASSWORD", "openemr"),
        openai_base_url=(
            os.getenv("OPENAI_BASE_URL") or "https://api.deepseek.com/v1"
        ).rstrip("/"),
        openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
        openai_model=os.getenv("OPENAI_MODEL") or "deepseek-chat",
        webhook_url=os.getenv("WEBHOOK_URL", "").strip(),
    )
