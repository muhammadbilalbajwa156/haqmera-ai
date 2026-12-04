"""Audit (aud-sec): every API response carries no-store, nosniff and a deny-all CSP, including errors."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from haqmera.config import Settings
from haqmera.main import create_app
from haqmera.security.dev_tokens import mint_token
from haqmera.storage.local import LocalDevRepository

SECRET = uuid4().hex


@pytest.fixture
def client():
    settings = Settings(
        _env_file=None, environment="test", ai_provider="disabled", dev_auth_secret=SECRET, otel_exporter="none"
    )
    with TestClient(create_app(settings, repo=LocalDevRepository())) as test_client:
        yield test_client


@pytest.mark.parametrize(
    ("path", "authorized", "status"),
    [("/api/v1/preferences", True, 200), ("/api/v1/profile", False, 401), ("/api/v1/evidence/x/download", True, 422)],
)
def test_api_responses_have_security_headers(client, path, authorized, status):
    headers = {"Authorization": f"Bearer {mint_token('header-worker', SECRET)}"} if authorized else {}
    response = client.get(path, headers=headers)
    assert response.status_code == status
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]


def test_health_is_nosniff(client):
    assert client.get("/health").headers["X-Content-Type-Options"] == "nosniff"
