"""Low-level OpenEMR REST API HTTP client with request/response trace buffer."""

from __future__ import annotations

from collections import deque
from typing import Any

import requests
import urllib3

from api.auth import OAuth2TokenManager
from config.settings import Settings, get_settings

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


class OpenEMRApiClient:
    """Thin requests.Session wrapper with Bearer auth and recent-exchange logging."""

    def __init__(
        self,
        settings: Settings | None = None,
        token_manager: OAuth2TokenManager | None = None,
        scope: str | None = None,
    ):
        self.settings = settings or get_settings()
        self.token_manager = token_manager or OAuth2TokenManager(self.settings)
        self.scope = scope
        self.session = requests.Session()
        self.recent_logs: deque[dict[str, Any]] = deque(maxlen=20)

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any | None = None,
        headers: dict[str, str] | None = None,
        auth: bool = True,
        token_override: str | None = None,
        timeout: int = 15,
    ) -> requests.Response:
        url = f"{self.settings.api_base_url}/{path.lstrip('/')}"
        req_headers = {"Accept": "application/json"}
        if auth:
            token = (
                token_override
                if token_override is not None
                else self.token_manager.get_access_token(scope=self.scope)
            )
            req_headers["Authorization"] = f"Bearer {token}"
        if headers:
            req_headers.update(headers)

        resp = self.session.request(
            method=method.upper(),
            url=url,
            params=params,
            json=json,
            headers=req_headers,
            verify=self.settings.verify_ssl,
            timeout=timeout,
        )
        self.recent_logs.append(
            {
                "method": method.upper(),
                "url": resp.url,
                "status_code": resp.status_code,
                "elapsed_ms": round(resp.elapsed.total_seconds() * 1000, 1),
                "request_body": json,
                "response_preview": resp.text[:500],
            }
        )
        return resp

    def close(self) -> None:
        self.session.close()
