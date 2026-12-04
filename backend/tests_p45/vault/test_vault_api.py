import sys
import wave
from datetime import timedelta
from hashlib import sha256
from io import BytesIO
from types import ModuleType
from urllib.parse import parse_qs, urlparse

import pytest

from haqmera.api.artifacts import collect_artifacts
from haqmera.evidence import vault as vault_module
from haqmera.runtime.errors import Unavailable
from haqmera.schemas.common import pakistan_today, utcnow
from haqmera.schemas.rights import EVIDENCE_MAX_BYTES
from haqmera.storage.diary import DiaryRepository
from haqmera.storage.objects import GCSObjectStore, user_prefix
from haqmera.storage.rights_store import build_rights_store
from tests_p45.vault.fixtures import app as app
from tests_p45.vault.support import OTHER, PDF, PREFIX, UID, auth, evidence, grant, pdf, upload

BASE = f"{PREFIX}/evidence"


def _image(fmt: str) -> bytes:
    from PIL import Image

    out = BytesIO()
    Image.new("RGB", (4, 4), "white").save(out, format=fmt)
    return out.getvalue()


def _wav() -> bytes:
    out = BytesIO()
    with wave.open(out, "wb") as recorder:
        recorder.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        recorder.writeframes(bytes(320))
    return out.getvalue()


VALID_TYPES = (
    ("image/jpeg", _image("JPEG")),
    ("image/png", _image("PNG")),
    ("image/webp", _image("WEBP")),
    ("application/pdf", PDF),
    ("text/plain", "ادائیگی کا ریکارڈ\n".encode()),
    ("text/plain", b"RIFF is the name mentioned in this chat."),
    ("audio/mpeg", b"\xff\xfb\x90\x64" + b"fixture"),
    ("audio/mp4", b"\x00\x00\x00\x14ftypM4A \x00\x00\x00\x00M4A "),
    ("audio/ogg", b"OggS\x00\x02" + bytes(20) + b"\x01\x08OpusHead"),
    ("audio/wav", _wav()),
)


@pytest.mark.parametrize(("mime", "content"), VALID_TYPES)
def test_phase5_upload_validates_and_downloads_supported_signatures(app, mime, content):
    client, _, _ = app
    creation = upload(client, data=content, kind=mime)
    assert creation.status_code == 201, creation.text
    saved = creation.json()["data"]
    assert saved["content_type"] == mime and saved["size_bytes"] == len(content)
    assert saved["sha256"] == sha256(content).hexdigest()
    assert saved["scan_status"] == "not_scanned"
    assert "storage_path" not in saved
    path = f"{BASE}/{saved['evidence_id']}"
    assert client.get(f"{path}/download", headers=auth()).status_code == 404
    url = client.get(f"{path}/url", headers=auth()).json()["data"]["url"]
    downloaded = client.get(url, headers=auth())
    assert downloaded.content == content and downloaded.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize(
    ("mime", "content"),
    (
        ("text/plain", PDF),
        ("image/png", b"PNG"),
        ("image/webp", b"RIFF\0\0\0\0WAVE"),
        ("audio/mpeg", b"ID3junk"),
        ("audio/ogg", b"OggS\x00\x02" + bytes(20) + b"\0\x80theora"),
        ("audio/mp4", b"\x00\x00\x00\x10ftypisom\0\0\0\0"),
        ("audio/wav", b"RIFF\0\0\0\0WEBP"),
        ("audio/wav", b"RIFF\0\0\0\0WAVEfmt "),
        ("audio/wav", _wav()[:-1]),
        ("image/webp", _image("WEBP") + b"trailing bytes"),
        ("text/plain", b"binary\0text"),
    ),
)
def test_declared_mime_must_match_bytes(app, mime, content):
    client, _, _ = app
    assert upload(client, data=content, kind=mime).status_code == 415


def test_malformed_stored_pdf_remains_downloadable_and_is_rejected_before_analysis(app, monkeypatch):
    client, repo, objects = app
    original = b"%PDF-1.7\n"
    item = evidence(UID, data=original)
    client.portal.call(repo.put_doc, UID, "evidence", item.evidence_id, item.model_dump(mode="json"))
    client.portal.call(objects.put, item.storage_path, original, item.content_type)
    module = ModuleType("haqmera.automation.evidence_ai")
    model_calls = []

    async def extract_document(*args, **kwargs):
        model_calls.append(True)
        return [], [], 0

    module.extract_document = extract_document
    monkeypatch.setitem(sys.modules, module.__name__, module)
    response = client.post(f"{BASE}/analyse", headers=auth(), json={"evidence_id": item.evidence_id})
    assert response.status_code == 415
    assert model_calls == []
    url = client.get(f"{BASE}/{item.evidence_id}/url", headers=auth()).json()["data"]["url"]
    assert client.get(url, headers=auth()).content == original


@pytest.mark.parametrize(
    ("size", "expected"),
    (
        (0, 422),
        (10 * 1024 * 1024 + 1, 201),
        (EVIDENCE_MAX_BYTES, 201),
        (EVIDENCE_MAX_BYTES + 1, 413),
    ),
)
def test_upload_alias_enforces_twenty_mib_before_storage(app, size, expected):
    client, _, _ = app
    content = pdf(b"x" * (size - len(pdf(b"")))) if size else b""
    assert len(content) == size
    assert upload(client, data=content).status_code == expected


def test_storage_and_retention_defaults_from_evidence_settings(app, monkeypatch):
    client, repo, objects = app
    monkeypatch.setenv("EVIDENCE_RETENTION_DAYS", "90")
    vault_module._deployment_settings.cache_clear()
    try:
        result = upload(client).json()["data"]
        assert result["retention_until"] == (pakistan_today() + timedelta(days=90)).isoformat()
        item = client.portal.call(build_rights_store(repo).get_evidence_item, UID, result["evidence_id"])
        assert item.storage_path == f"{user_prefix('evidence', UID)}{item.evidence_id}"
        assert client.portal.call(objects.get, item.storage_path) == PDF
    finally:
        vault_module._deployment_settings.cache_clear()


def test_duplicate_ids_are_private_and_idempotency_conflicts_before_object_write(app):
    client, _, objects = app
    grant(client, OTHER)
    items = [upload(client, key=key) for key in ("first", "first", "second")]
    assert [r.status_code for r in items] == [201, 200, 200]
    assert len({r.json()["data"]["evidence_id"] for r in items}) == 1
    assert upload(client, key="first", data=pdf(b"another payload")).status_code == 409
    assert upload(client, key="first", category="document").status_code == 409
    assert upload(client, OTHER, key="first").status_code == 201
    assert len(list(objects.root.rglob("*/*/*"))) == 2


def test_filtered_cursor_spans_legacy_and_modern_items(app):
    client, _, _ = app
    first = upload(client, legacy=True, category="payment_screenshot")
    second = upload(client, data=pdf(b"two"), category="bank_transfer")
    upload(client, data=pdf(b"three"), category="photo")
    expected = {r.json()["data"]["evidence_id"] for r in (first, second)}
    params = {"category": "bank_transfer", "limit": 1}
    page = client.get(BASE, params=params, headers=auth()).json()["data"]
    rest = client.get(BASE, params={**params, "cursor": page["next_cursor"]}, headers=auth()).json()["data"]
    assert rest["next_cursor"] is None
    assert {row["evidence_id"] for row in page["items"] + rest["items"]} == expected


def test_old_and_new_upload_dedupe_against_shared_collection(app):
    client, _, objects = app
    original = upload(client, legacy=True).json()["data"]
    assert upload(client).json()["data"]["evidence_id"] == original["evidence_id"]
    modern = upload(client, data=pdf(b"modern")).json()["data"]
    assert upload(client, legacy=True, data=pdf(b"modern")).json()["data"]["evidence_id"] == modern["evidence_id"]
    assert len(list(objects.root.rglob("*/*/*"))) == 2


def test_delete_immediately_hides_metadata_and_removes_bytes_but_keeps_access_log(app):
    client, repo, objects = app
    item = upload(client, key="original").json()["data"]
    eid = item["evidence_id"]
    path = f"{BASE}/{eid}"
    assert client.get(path, headers=auth()).status_code == 200
    url = client.get(f"{path}/url", headers=auth()).json()["data"]["url"]
    assert client.get(url, headers=auth()).status_code == 200
    assert client.delete(path, headers=auth()).status_code == 200
    assert client.delete(path, headers=auth()).status_code == 200
    assert client.get(url, headers=auth()).status_code == 404
    assert client.get(path, headers=auth()).status_code == 404
    assert client.get(BASE, headers=auth()).json()["data"]["items"] == []
    assert client.portal.call(objects.get, f"{user_prefix('evidence', UID)}{eid}") is None
    logs = client.portal.call(build_rights_store(repo).list_evidence_access, UID, eid)
    assert {entry.action for entry in logs} == {"upload", "view_metadata", "download_url", "download", "delete"}
    assert len([entry for entry in logs if entry.action == "delete"]) == 1
    assert upload(client, key="original").status_code == 404
    assert upload(client, key="replacement").status_code == 201


def test_failed_object_deletion_is_collected_by_existing_scheduler(app, monkeypatch):
    client, repo, objects = app
    eid = upload(client).json()["data"]["evidence_id"]
    original = objects.delete

    async def unavailable(path):
        raise Unavailable()

    monkeypatch.setattr(objects, "delete", unavailable)
    assert client.delete(f"{BASE}/{eid}", headers=auth()).status_code == 503
    assert client.get(f"{BASE}/{eid}", headers=auth()).status_code == 404
    monkeypatch.setattr(objects, "delete", original)
    from functools import partial

    client.portal.call(partial(collect_artifacts, DiaryRepository(repo), objects, utcnow(), limit=10))
    assert client.portal.call(objects.get, f"{user_prefix('evidence', UID)}{eid}") is None


@pytest.mark.parametrize("signing_available", [True, False])
def test_gcs_signing_uses_v4_and_falls_back_when_credentials_cannot_sign(app, signing_available):
    client, _, _ = app
    eid = upload(client).json()["data"]["evidence_id"]
    calls = []

    class Bucket:
        def blob(self, path):
            calls.append(path)
            return self

        def generate_signed_url(self, **kwargs):
            calls.append(kwargs)
            if not signing_available:
                raise AttributeError("credentials cannot sign")
            return "https://signed.example.invalid/private"

    client.app.state.services.objects = GCSObjectStore(Bucket())
    result = client.get(f"{BASE}/{eid}/url", headers=auth()).json()["data"]
    assert calls[0] == f"{user_prefix('evidence', UID)}{eid}"
    assert calls[1]["version"] == "v4" and calls[1]["method"] == "GET"
    assert calls[1]["expiration"].total_seconds() == result["expires_in"] == 300
    if signing_available:
        assert result["url"] == "https://signed.example.invalid/private"
    else:
        assert parse_qs(urlparse(result["url"]).query)["token"]


def test_legacy_diary_can_unlink_deleted_receipts_but_cannot_reattach(app):
    client, repo, _ = app
    eid = upload(client, legacy=True).json()["data"]["evidence_id"]
    diary = f"{PREFIX}/diary/records"
    record = client.post(
        diary,
        json={"kind": "work_day", "work_date": pakistan_today().isoformat(), "evidence_ids": [eid]},
        headers={**auth(), "Idempotency-Key": "diary-one"},
    )
    assert record.status_code == 201, record.text
    rid = record.json()["data"]["record_id"]
    assert client.delete(f"{BASE}/{eid}", headers=auth()).status_code == 200
    detached = client.patch(f"{diary}/{rid}", headers=auth(), json={"base_version": 1, "evidence_ids": []})
    assert detached.status_code == 200, detached.text
    assert detached.json()["data"]["evidence_ids"] == []
    response = client.patch(f"{diary}/{rid}", headers=auth(), json={"base_version": 2, "evidence_ids": [eid]})
    assert response.status_code == 404
    rights = build_rights_store(repo)
    tombstone = client.portal.call(rights.get_evidence_item, UID, eid)
    assert tombstone.status == "deleted"
    assert client.delete(f"{BASE}/{eid}", headers=auth()).status_code == 200
