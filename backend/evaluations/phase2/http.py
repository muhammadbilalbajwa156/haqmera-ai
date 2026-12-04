"""In-process API with signed dev auth and a fresh in-memory repository."""

from dataclasses import dataclass, field
from secrets import token_urlsafe

from fastapi.testclient import TestClient
from httpx import Response

from haqmera.config import Settings
from haqmera.main import create_app
from haqmera.security.dev_tokens import mint_token
from haqmera.storage.local import LocalDevRepository

PROFILE_CONSENT = "store_profile_details"
EMPLOYMENT_CONSENT = "store_employment_details"
WAGE_CONSENT = "store_wage_records"
ONBOARDING_CONSENTS = {PROFILE_CONSENT: True, EMPLOYMENT_CONSENT: True}


@dataclass(frozen=True)
class Worker:
    client: TestClient
    uid: str
    token: str = field(repr=False)

    def request(self, method: str, path: str, **kwargs) -> Response:
        headers = {"Authorization": f"Bearer {self.token}", **kwargs.pop("headers", {})}
        return self.client.request(method, f"/api/v1{path}", headers=headers, **kwargs)

    def get(self, path: str, **kwargs) -> dict | list:
        return data(self.request("GET", path, **kwargs))

    def send(self, method: str, path: str, body: dict, *, status: int = 200, **kwargs) -> dict | list:
        return data(self.request(method, path, json=body, **kwargs), status)


def settings_for(mode: str) -> Settings:
    options = {
        "environment": "test",
        "storage_backend": "local-dev",
        "auth_mode": "dev",
        "dev_auth_secret": token_urlsafe(32),
        "otel_exporter": "none",
        "rate_limit_per_minute": 1000,
        "enable_dev_endpoints": False,
    }
    if mode == "live":
        return Settings(_env_file=None, **options)
    return Settings(_env_file=None, ai_provider="disabled", **options)


def make_client(settings: Settings) -> tuple[TestClient, LocalDevRepository]:
    repo = LocalDevRepository()
    return TestClient(create_app(settings, repo=repo), raise_server_exceptions=False), repo


def worker_for(client: TestClient, uid: str, settings: Settings) -> Worker:
    return Worker(client, uid, mint_token(uid, settings.dev_auth_secret.get_secret_value(), ttl_seconds=3600))


def data(response: Response, status: int = 200) -> dict | list:
    assert response.status_code == status, f"HTTP {response.status_code}, expected {status}"
    envelope = response.json()
    assert envelope["ok"] is True and envelope["error"] is None
    return envelope["data"]


def assert_error(response: Response, status: int, code: str) -> None:
    assert response.status_code == status, f"HTTP {response.status_code}, expected {status}"
    envelope = response.json()
    assert envelope["ok"] is False and envelope["data"] is None
    assert envelope["error"]["code"] == code
