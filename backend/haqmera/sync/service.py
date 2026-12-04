"""Apply each offline operation independently and preserve concurrent corrections."""

import logging
import re
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from pydantic import ValidationError

from haqmera.runtime.errors import InvalidRequest, RuntimeFailure
from haqmera.runtime.idempotency import validate_key
from haqmera.schemas.common import ErrorCode
from haqmera.schemas.diary import (
    DiaryRecord,
    DiaryRecordPatch,
    RecordSource,
    SyncItemResult,
    SyncOperation,
    SyncResponse,
)
from haqmera.storage.diary import DiaryRepository, RecordKeyConflict, VersionConflict
from haqmera.storage.records import DEFAULT_EMPLOYMENT_ID

ResolveEmployment = Callable[[str | None], Awaitable[str]]
Monitor = Callable[[str, set[str]], Awaitable[None]]
_log = logging.getLogger(__name__)


async def sync_records(
    store: DiaryRepository,
    user_id: str,
    operations: Sequence[Any],
    *,
    resolve_employment: ResolveEmployment,
    after_writes: Monitor | None = None,
) -> SyncResponse:
    results: list[SyncItemResult] = []
    changes: dict[str, set[str]] = {}
    for raw in operations:
        raw_id = raw.get("record_id") if isinstance(raw, dict) else getattr(raw, "record_id", None)
        record_id = raw_id if isinstance(raw_id, str) and re.fullmatch(r"[A-Za-z0-9_-]{8,64}", raw_id) else ""
        try:
            item = SyncOperation.model_validate(raw)
            validate_key(item.idempotency_key)
            if item.op == "create":
                if item.record is None or item.patch is not None or item.base_version is not None:
                    raise InvalidRequest()
                requested = item.record.employment_id
                employment_id = await resolve_employment(requested) if requested is not None else DEFAULT_EMPLOYMENT_ID
                draft = DiaryRecord(
                    **item.record.model_dump(exclude={"employment_id"}),
                    user_id=user_id,
                    employment_id=employment_id,
                    record_id=item.record_id,
                    idempotency_key=item.idempotency_key,
                    source=RecordSource.OFFLINE_SYNC,
                )
                record, applied = await store.create_sync_record(draft, bind_primary=requested is None)
                trigger = "record_created"
            else:
                if item.record is not None or item.base_version is None:
                    raise InvalidRequest()
                delete = item.op == "delete"
                if delete:
                    if item.patch is not None:
                        raise InvalidRequest()
                    patch = DiaryRecordPatch(base_version=item.base_version)
                else:
                    if item.patch is None or item.patch.base_version != item.base_version:
                        raise InvalidRequest()
                    patch = item.patch
                record, applied = await store.mutate_record(
                    user_id, item.record_id, patch, delete=delete, idempotency_key=item.idempotency_key
                )
                trigger = "record_deleted" if delete else "record_updated"
            if applied:
                changes.setdefault(trigger, set()).add(record.employment_id)
            results.append(
                SyncItemResult(
                    record_id=item.record_id,
                    result="applied" if applied else "duplicate",
                    server_version=record.version,
                )
            )
        except VersionConflict as exc:
            results.append(
                SyncItemResult(
                    record_id=record_id,
                    result="conflict",
                    server_version=exc.current.version,
                    server_record=exc.current,
                    error_code=exc.error_code,
                )
            )
        except RecordKeyConflict as exc:
            current = exc.current or await _conflict_record(store, user_id, record_id)
            results.append(
                SyncItemResult(
                    record_id=record_id,
                    result="conflict",
                    server_record=current,
                    server_version=current.version if current else None,
                    error_code=exc.error_code,
                )
            )
        except (RuntimeFailure, ValidationError) as exc:
            code = exc.error_code if isinstance(exc, RuntimeFailure) else ErrorCode.VALIDATION_ERROR
            results.append(SyncItemResult(record_id=record_id, result="rejected", error_code=code))
        except Exception as exc:
            _log.warning("phase3_sync_item_failed", extra={"error_type": type(exc).__name__})
            results.append(SyncItemResult(record_id=record_id, result="rejected", error_code=ErrorCode.INTERNAL_ERROR))
    if after_writes is not None:
        for trigger, jobs in changes.items():
            await after_writes(trigger, jobs)
    return SyncResponse(results=results)


async def _conflict_record(store: DiaryRepository, user_id: str, record_id: str) -> DiaryRecord | None:
    if not record_id:
        return None
    try:
        return await store.get_record(user_id, record_id)
    except RuntimeFailure:
        return None
