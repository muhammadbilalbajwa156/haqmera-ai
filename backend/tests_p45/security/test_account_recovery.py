"""Account deletion recovery and complete exports without live services."""

import json
import os
from datetime import timedelta
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from google.cloud.firestore_v1 import AsyncClient
from google.cloud.firestore_v1.async_aggregation import AsyncAggregationQuery

from haqmera.api import internal
from haqmera.config import Settings
from haqmera.core.interfaces import Principal
from haqmera.main import create_app
from haqmera.runtime.errors import AuthUnavailable, NotFound, Unavailable
from haqmera.schemas.common import utcnow
from haqmera.security.scheduler_auth import require_scheduler
from haqmera.storage.collections import EXPORTED_COLLECTIONS
from haqmera.storage.firestore import FirestoreRepository
from haqmera.storage.local import LocalDevRepository
from haqmera.storage.objects import LocalObjectStore, user_prefix
from haqmera.storage.records import key_digest
from tests_p45.vault.support import PREFIX, SECRET, UID, auth


class FakeFirebase:
    def __init__(self):
        self.exists = True
        self.calls = 0
        self.interrupt = False
        self.unavailable = False

    async def verify(self, token):
        return Principal(UID, "firebase")

    async def delete_account(self, uid):
        assert uid == UID
        self.calls += 1
        if self.unavailable:
            raise AuthUnavailable()
        existed, self.exists = self.exists, False
        if self.interrupt:
            self.interrupt = False
            raise Unavailable()
        return existed

    def close(self):
        pass


def _app(repo, objects, firebase=None):
    settings = Settings(
        _env_file=None,
        environment="test",
        ai_provider="disabled",
        auth_mode="firebase" if firebase else "dev",
        dev_auth_secret=SECRET,
        otel_exporter="none",
    )
    app = create_app(settings, repo=repo)
    app.state.services.objects = objects
    if firebase:
        app.state.services.firebase = firebase
    app.dependency_overrides[require_scheduler] = lambda: None
    return app


def _firestore_factory():
    if not os.getenv("FIRESTORE_EMULATOR_HOST"):
        pytest.skip("Set FIRESTORE_EMULATOR_HOST to run Firestore storage tests.")
    project = f"demo-haqmera-{uuid4().hex[:12]}"
    return lambda: FirestoreRepository(AsyncClient(project=project))


async def _fence(repo):
    if isinstance(repo, FirestoreRepository):
        return (await repo._deletion(UID).get()).to_dict()
    return repo._users["/account_deletions"]["workers"][key_digest(UID)]


def _interrupt_after(monkeypatch, owner, method, *, when=lambda args: True):
    original = getattr(owner, method)

    async def interrupted(*args, **kwargs):
        outcome = await original(*args, **kwargs)
        if when(args):
            raise Unavailable()
        return outcome

    monkeypatch.setattr(owner, method, interrupted)


@pytest.mark.parametrize("backend", ["local", "firestore"])
@pytest.mark.parametrize("phase", ["fence", "objects", "firestore", "sign-in", "done"])
def test_scheduler_resumes_after_interrupted_account_deletion(tmp_path, monkeypatch, backend, phase):
    if backend == "local":
        monkeypatch.chdir(tmp_path)

        def repo_factory():
            return LocalDevRepository(".local_data/recovery.json")
    else:
        repo_factory = _firestore_factory()
    repo = repo_factory()
    objects = LocalObjectStore(tmp_path / "objects")
    firebase = FakeFirebase()
    paths = [f"{user_prefix(kind, UID)}original" for kind in ("evidence", "reports")]
    with TestClient(_app(repo, objects, firebase)) as client:
        client.portal.call(repo.put_doc, UID, "audit", "audit-one", {"user_id": UID})
        client.portal.call(repo.put_doc, "other", "audit", "other-audit", {"user_id": "other"})
        if backend == "firestore":
            nested = repo._collection(UID, "audit").document("missing-parent").collection("nested").document("entry")
            client.portal.call(nested.set, {"user_id": UID})
        for path in paths:
            client.portal.call(objects.put, path, b"original", "application/octet-stream")
        with monkeypatch.context() as interruption:
            if phase == "fence":
                _interrupt_after(interruption, repo, "start_account_deletion")
            elif phase == "objects":
                _interrupt_after(
                    interruption, objects, "delete_prefix", when=lambda args: args[0].startswith("reports/")
                )
            elif phase == "firestore":
                _interrupt_after(interruption, repo, "delete_user")
            elif phase == "sign-in":
                firebase.interrupt = True
            else:
                _interrupt_after(
                    interruption, repo, "replace_account_deletion", when=lambda args: args[2].get("phase") == "done"
                )
            result = client.request(
                "DELETE", f"{PREFIX}/account", headers=auth(), json={"confirmation": "DELETE MY ACCOUNT"}
            )
            assert result.status_code == 503, result.text
        assert (client.portal.call(_fence, repo).get("deleted") is True) == (phase == "done")
        with pytest.raises(NotFound):
            client.portal.call(repo.check_active, UID)
        if phase == "done":
            # A write sent by another replica before the fence can reach object storage late.
            client.portal.call(objects.put, paths[0], b"late", "application/octet-stream")

    # A fresh repository and app simulate process loss, without another worker request.
    clock = utcnow() + timedelta(minutes=10)
    monkeypatch.setattr(internal, "utcnow", lambda: clock)
    repo = repo_factory()
    with TestClient(_app(repo, LocalObjectStore(objects.root), firebase)) as client:
        assert client.post("/internal/jobs/run-due").is_success
        assert client.portal.call(repo.get_doc, UID, "audit", "audit-one") is None
        if backend == "firestore":
            nested = repo._collection(UID, "audit").document("missing-parent").collection("nested").document("entry")
            assert not client.portal.call(nested.get).exists
        assert client.portal.call(repo.get_doc, "other", "audit", "other-audit") == {"user_id": "other"}
        assert all(client.portal.call(objects.get, path) is None for path in paths)
        assert not firebase.exists
        result = client.portal.call(_fence, repo)
        assert result["deleted"] is True
        assert result["auth_account_deleted"] is True
        assert "audit" in result["deleted_collections"]
        assert firebase.calls == (2 if phase == "sign-in" else 1)
        with pytest.raises(NotFound):
            client.portal.call(repo.put_doc, UID, "audit", "late", {"user_id": UID})
        calls = firebase.calls
        assert client.post("/internal/jobs/run-due").is_success
        assert firebase.calls == calls


def test_json_and_zip_export_include_more_than_one_thousand_records_per_phase(tmp_path):
    repo = _firestore_factory()()
    collections = ("wages", "facts", "diary", "assessments", "investigations")
    expected = set(range(1001))

    async def seed():
        for collection in collections:
            for start in range(0, len(expected), 400):
                batch = repo.client.batch()
                for number in range(start, min(start + 400, len(expected))):
                    ref = repo._collection(UID, collection).document(f"record-{number:04d}")
                    batch.set(ref, {"user_id": UID, "number": number})
                await batch.commit()
            await repo.put_doc("other", collection, "private", {"user_id": "other", "number": -1})
        await repo.put_doc(UID, "sync", "internal", {"user_id": UID})

    with TestClient(_app(repo, LocalObjectStore(tmp_path / "objects"))) as client:
        client.portal.call(seed)
        for fmt in ("json", "zip"):
            response = client.get(f"{PREFIX}/account/export", params={"format": fmt}, headers=auth())
            assert response.status_code == 200
            if fmt == "zip":
                with ZipFile(BytesIO(response.content)) as archive:
                    exported = json.loads(archive.read("account.json"))["data"]
            else:
                exported = response.json()["data"]["data"]
            assert set(exported) == set(EXPORTED_COLLECTIONS)
            for collection in collections:
                assert len(exported[collection]) == len(expected), collection
                assert {row["number"] for row in exported[collection]} == expected


@pytest.mark.parametrize("fmt", ["json", "zip"])
def test_export_fails_instead_of_returning_incomplete_snapshot(tmp_path, monkeypatch, fmt):
    repo = _firestore_factory()()

    async def count_including_missing_doc(self, **kwargs):
        return [[SimpleNamespace(value=1)]]

    monkeypatch.setattr(AsyncAggregationQuery, "get", count_including_missing_doc)
    with TestClient(_app(repo, LocalObjectStore(tmp_path / "objects"))) as client:
        response = client.get(f"{PREFIX}/account/export", params={"format": fmt}, headers=auth())
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "STORAGE_UNAVAILABLE"


def test_legacy_pending_fence_retries_firebase_error_without_marking_done(tmp_path, monkeypatch):
    repo = _firestore_factory()()
    firebase = FakeFirebase()
    firebase.unavailable = True
    now = utcnow()
    monkeypatch.setattr(internal, "utcnow", lambda: now)
    with TestClient(_app(repo, LocalObjectStore(tmp_path / "objects"), firebase)) as client:
        client.portal.call(repo.put_doc, UID, "audit", "old-audit", {"user_id": UID})
        client.portal.call(repo._deletion(UID).set, {"user_id": UID, "started_at": now, "cleanup_after": now})
        assert client.post("/internal/jobs/run-due").is_success
        pending = client.portal.call(_fence, repo)
        assert pending["phase"] == "sign_in" and not pending.get("deleted")
        assert client.portal.call(repo.get_doc, UID, "audit", "old-audit") is None
        assert firebase.exists
        firebase.unavailable = False
        now += timedelta(minutes=2)
        assert client.post("/internal/jobs/run-due").is_success
        completed = client.portal.call(_fence, repo)
        assert completed["deleted"] and completed["auth_account_deleted"]
        assert "user_id" not in completed
        assert firebase.calls == 2
