import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from google.cloud.firestore_v1 import AsyncClient

from haqmera.config import Settings
from haqmera.main import create_app
from haqmera.storage.firestore import FirestoreRepository
from haqmera.storage.local import LocalDevRepository
from haqmera.storage.objects import LocalObjectStore
from haqmera.storage.rights_store import build_rights_store
from tests_p45.vault.support import SECRET, grant


@pytest.fixture(params=["local", "firestore"])
async def storage(request):
    if request.param == "firestore":
        if not os.getenv("FIRESTORE_EMULATOR_HOST"):
            pytest.skip("Set FIRESTORE_EMULATOR_HOST to run Firestore storage tests.")
        repo = FirestoreRepository(AsyncClient(project=f"demo-haqmera-{uuid4().hex[:10]}"))
    else:
        repo = LocalDevRepository()
    uid = f"phase45-{uuid4().hex}"
    yield build_rights_store(repo), repo, uid
    await repo.delete_user(uid)
    await repo.delete_user(f"{uid}-other")


@pytest.fixture
def app(tmp_path):
    repo = LocalDevRepository()
    settings = Settings(
        _env_file=None,
        environment="test",
        ai_provider="disabled",
        dev_auth_secret=SECRET,
        otel_exporter="none",
        rate_limit_per_minute=1000,
    )
    app = create_app(settings, repo=repo)
    app.state.services.objects = LocalObjectStore(tmp_path / "objects")
    with TestClient(app) as client:
        grant(client)
        yield client, repo, app.state.services.objects
