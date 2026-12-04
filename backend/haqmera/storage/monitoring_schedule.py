"""One-time, resumable deadline seeding for jobs stored before scheduled monitoring."""

from datetime import datetime
from re import fullmatch
from typing import Any

from google.api_core.exceptions import AlreadyExists, FailedPrecondition

from haqmera.runtime.errors import NotFound
from haqmera.storage.diary import DiaryRepository
from haqmera.storage.firestore import FirestoreRepository, storage_errors
from haqmera.storage.local import LocalDevRepository
from haqmera.storage.records import document_id

_CHECKPOINT = "monitoring-bootstrap"
_LOCAL_SYSTEM = "/system_jobs"
_SOURCES = ("employment", "terms")


async def _seed_page(store: DiaryRepository, rows: list[tuple[str, dict[str, Any]]], now: datetime) -> None:
    for _, data in rows:
        uid, job = data.get("user_id"), data.get("employment_id")
        if not isinstance(uid, str) or not isinstance(job, str) or not fullmatch(r"[A-Za-z0-9_-]{8,64}", job):
            continue
        try:
            await store.seed_monitoring_job(uid, job, now)
        except NotFound:
            # The account deletion fence is already in place.
            continue


def _advance(checkpoint: dict, rows: list[tuple[str, dict[str, Any]]], limit: int) -> dict:
    if len(rows) == limit:
        return {**checkpoint, "cursor": rows[-1][0]}
    return {"source": checkpoint["source"] + 1}


@storage_errors
async def backfill_monitoring_deadlines(store: DiaryRepository, now: datetime, *, limit: int) -> None:
    repo = store.repo
    if isinstance(repo, FirestoreRepository):
        ref = repo.client.collection("system_jobs").document(_CHECKPOINT)
        snap = await ref.get()
        checkpoint = snap.to_dict() or {"source": 0}
        if checkpoint["source"] >= len(_SOURCES):
            return
        collection = _SOURCES[checkpoint["source"]]
        query = repo.client.collection_group(collection).order_by("__name__")
        if cursor := checkpoint.get("cursor"):
            query = query.start_after({"__name__": repo.client.document(cursor)})
        rows = []
        async for item in query.limit(limit).stream():
            path = item.reference.path
            data = item.to_dict()
            parts = path.split("/")
            uid = data.get("user_id")
            owned = len(parts) == 4 and parts[0] == "users" and isinstance(uid, str) and parts[1] == document_id(uid)
            rows.append((path, data if owned else {}))
        await _seed_page(store, rows, now)
        updated = _advance(checkpoint, rows, limit)
        try:
            if snap.exists:
                await ref.update(
                    updated | {"cursor": updated.get("cursor")},
                    option=repo.client.write_option(last_update_time=snap.update_time),
                )
            else:
                await ref.create(updated)
        except (AlreadyExists, FailedPrecondition):
            pass  # Another scheduler invocation advanced the checkpoint.
        return

    assert isinstance(repo, LocalDevRepository)
    async with repo._lock:
        original = repo._read(_LOCAL_SYSTEM, "checkpoints", _CHECKPOINT)
        checkpoint = original or {"source": 0}
        if checkpoint["source"] >= len(_SOURCES):
            return
        collection = _SOURCES[checkpoint["source"]]
        cursor = checkpoint.get("cursor") or ""
        rows = sorted(
            (f"{document_id(uid)}/{key}", row)
            for uid, data in repo._users.items()
            for key, row in data.get(collection, {}).items()
            if f"{document_id(uid)}/{key}" > cursor
        )[:limit]
    await _seed_page(store, rows, now)
    async with repo._lock:
        if repo._read(_LOCAL_SYSTEM, "checkpoints", _CHECKPOINT) == original:
            repo._write(_LOCAL_SYSTEM, "checkpoints", _CHECKPOINT, _advance(checkpoint, rows, limit))
