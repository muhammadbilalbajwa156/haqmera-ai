"""Retryable publication and scheduled collection of private objects."""

from collections.abc import Awaitable, Callable
from datetime import datetime
from hashlib import sha256

from haqmera.core.phase3 import ObjectStore
from haqmera.runtime.errors import NotFound, RuntimeFailure, Unavailable
from haqmera.schemas.diary import Evidence, ReportMeta
from haqmera.storage.diary import DiaryRepository


async def publish_artifact[T: (Evidence, ReportMeta)](
    store: DiaryRepository,
    objects: ObjectStore,
    collection: str,
    artifact_id: str,
    candidate: T,
    data: bytes,
    content_type: str,
    register: Callable[[T], Awaitable[T]],
) -> T:
    uid, path = candidate.user_id, candidate.storage_path
    lease, staged = await store.claim_artifact(uid, collection, artifact_id, path, candidate)
    ready = type(candidate).model_validate(staged)
    try:
        # Use the original metadata whenever a previous attempt already finished the object upload.
        existing = await objects.get(path)
        if existing is None:
            if ready.sha256 != candidate.sha256:
                ready = candidate
                await store.update_artifact(uid, path, lease, meta=ready)
            await store.repo.check_active(uid)
            await objects.put(path, data, content_type)
        elif sha256(existing).hexdigest() != ready.sha256:
            raise Unavailable()
        if isinstance(candidate, Evidence):
            ready = ready.model_copy(update={"kind": candidate.kind})
        result = await register(ready)
        await store.repo.check_active(uid)
    except NotFound:
        # The account fence was raised during the upload. The delayed sweep covers process loss here.
        await objects.delete(path)
        raise
    except RuntimeFailure:
        try:
            await store.update_artifact(uid, path, lease)
        except RuntimeFailure:
            pass  # The lease and collection deadline remain durable.
        raise
    if result.storage_path == path:
        try:
            await store.update_artifact(uid, path, lease, finished=True)
        except RuntimeFailure:
            pass  # The collector checks committed metadata before removing the stage.
    return result


async def collect_artifacts(store: DiaryRepository, objects: ObjectStore, now: datetime, *, limit: int) -> None:
    for uid, stage_id in await store.list_expired_artifacts(now, limit=limit):
        try:
            if claim := await store.claim_expired_artifact(uid, stage_id, now):
                path, lease = claim
                await objects.delete(path)
                await store.update_artifact(uid, path, lease, finished=True)
        except RuntimeFailure:
            continue
