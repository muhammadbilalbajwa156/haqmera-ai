"""Audit (aud-sec): paid provider routes must fail closed when the shared (cross-instance) rate limiter is down."""

from uuid import uuid4

from fastapi.testclient import TestClient

from haqmera.config import Settings
from haqmera.main import create_app
from haqmera.runtime.errors import Unavailable
from haqmera.security.dev_tokens import mint_token
from haqmera.storage.local import LocalDevRepository

SECRET = uuid4().hex


class BrokenSharedLimiter:
    """Behaves like FirestoreWindowLimiter when Firestore is unreachable."""

    def __init__(self) -> None:
        self.calls: list[bool] = []

    async def check(self, user_id: str, *, fail_closed: bool = False) -> None:
        self.calls.append(fail_closed)
        if fail_closed:
            raise Unavailable()


class RecordingLibrary:
    def __init__(self) -> None:
        self.calls = 0

    async def search(self, body, *, ctx):
        self.calls += 1
        raise AssertionError("the paid search provider must not be reached")


def test_legal_library_search_fails_closed_without_shared_limiter():
    settings = Settings(
        _env_file=None, environment="test", ai_provider="disabled", dev_auth_secret=SECRET, otel_exporter="none"
    )
    app = create_app(settings, repo=LocalDevRepository())
    limiter, library = BrokenSharedLimiter(), RecordingLibrary()
    app.state.services.__dict__["shared_limiter"] = limiter
    app.state.legal_library = library
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/rights/library/search",
            json={"query": "minimum wage Punjab", "language": "en"},
            headers={"Authorization": f"Bearer {mint_token('limit-worker', SECRET)}"},
        )
    assert limiter.calls == [True]
    assert response.status_code == 503, response.text
    assert library.calls == 0
