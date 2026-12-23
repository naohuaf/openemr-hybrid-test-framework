"""OAuth2 Password Grant token manager with automatic expiry caching."""

from __future__ import annotations

import time
from typing import Any

import requests
import urllib3

from config.settings import Settings, get_settings

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


class OAuth2TokenManager:
    """Manages OAuth2 access tokens per scope with proactive refresh before expiry."""

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self._cache: dict[str, tuple[str, float]] = {}

    def request_token_raw(
        self,
        *,
        username: str | None = None,
        password: str | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
        grant_type: str = "password",
        user_role: str = "users",
        scope: str | None = None,
    ) -> requests.Response:
        """Send a raw OAuth2 token request (used by auth negative & scope tests)."""
        payload: dict[str, Any] = {
            "grant_type": grant_type,
            "user_role": user_role,
            "username": self.settings.admin_user if username is None else username,
            "password": self.settings.admin_pass if password is None else password,
            "client_id": self.settings.client_id if client_id is None else client_id,
            "client_secret": (
                self.settings.client_secret if client_secret is None else client_secret
            ),
            "scope": self.settings.oauth_scopes if scope is None else scope,
        }
        return requests.post(
            self.settings.oauth_token_url,
            data=payload,
            verify=self.settings.verify_ssl,
            timeout=15,
        )

    def get_access_token(self, scope: str | None = None, force_refresh: bool = False) -> str:
        effective_scope = self.settings.oauth_scopes if scope is None else scope
        now = time.monotonic()
        if not force_refresh and effective_scope in self._cache:
            token, expires_at = self._cache[effective_scope]
            if now < expires_at:
                return token

        resp = self.request_token_raw(scope=effective_scope)
        if resp.status_code != 200:
            raise RuntimeError(
                f"Failed to acquire OAuth2 token ({resp.status_code}): {resp.text}"
            )
        body = resp.json()
        token = body["access_token"]
        ttl = int(body.get("expires_in", 3600))
        # Refresh 60s before expiry to prevent mid-test token expiration.
        self._cache[effective_scope] = (token, now + max(ttl - 60, 30))
        return token
