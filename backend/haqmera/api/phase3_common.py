"""Shared Phase 3 request validation and integration helpers."""

import logging
from datetime import date
from importlib import import_module
from typing import Annotated, Literal

from fastapi import Path, Query, Request

from haqmera.api.routes import services
from haqmera.assistant.employment import list_employment
from haqmera.assistant.preferences import get_preferences
from haqmera.core.interfaces import Principal, Repository
from haqmera.core.localization import Locale
from haqmera.runtime.errors import InvalidRequest, NotFound, NotImplementedFeature
from haqmera.schemas.common import pakistan_today
from haqmera.storage.diary import DiaryRepository
from haqmera.storage.records import DEFAULT_EMPLOYMENT_ID

_ID = r"^[A-Za-z0-9_-]{8,64}$"
Phase3Id = Annotated[str, Path(pattern=_ID)]
JobQuery = Annotated[str | None, Query(pattern=_ID)]
Trigger = Literal["record_created", "record_updated", "record_deleted", "wage_entry", "terms_changed", "scheduled"]
_log = logging.getLogger(__name__)


def diary_store(request: Request) -> DiaryRepository:
    return DiaryRepository(services(request).repo, enforce_wage_consent=True)


def integration(module: str, name: str):
    try:
        return getattr(import_module(module), name)
    except ModuleNotFoundError as exc:
        if exc.name is not None and (module == exc.name or module.startswith(f"{exc.name}.")):
            raise NotImplementedFeature() from None
        raise


async def worker_locale(repo: Repository, user_id: str) -> Locale:
    prefs = await get_preferences(repo, user_id)
    return Locale(prefs.language, prefs.script)


async def job_ids(repo: Repository, principal: Principal, requested: str | None) -> tuple[str, str]:
    jobs = await list_employment(repo, principal)
    owned = {job.employment_id: job for job in jobs if job.user_id == principal.user_id}
    primary = next((job.employment_id for job in owned.values() if job.is_primary), DEFAULT_EMPLOYMENT_ID)
    if requested is None or requested == primary:
        return primary, primary
    if requested in owned:
        return requested, primary
    archived = await repo.get_doc(principal.user_id, "archived_employment", requested)
    if archived is not None and archived.get("user_id") == principal.user_id:
        return requested, primary
    store = DiaryRepository(repo)
    # Terms can outlive an employment profile removed through the Phase 2 API.
    if await store.list_terms(principal.user_id, requested):
        return requested, primary
    if requested == DEFAULT_EMPLOYMENT_ID and (
        await store.list_records(principal.user_id, employment_id=requested, include_deleted=True, limit=1)
        or any(
            entry.employment_id in {None, DEFAULT_EMPLOYMENT_ID}
            for entry in await repo.list_wage_entries(principal.user_id)
        )
    ):
        return requested, primary
    raise NotFound()


def check_period(start: date, end: date) -> date:
    today = pakistan_today()
    if end > today or start > end or (end - start).days > 366:
        raise InvalidRequest()
    return today


async def monitor(
    store: DiaryRepository, user_id: str, trigger: Trigger, employment_ids: set[str] | None = None
) -> None:
    # Reconciliation can be retried without turning an already-committed write into an apparent failure.
    try:
        run = integration("haqmera.monitoring.service", "run_monitoring")
        await run(store, store.repo, user_id, trigger=trigger, employment_ids=employment_ids)
    except NotImplementedFeature:
        pass
    except Exception as exc:
        _log.warning("phase3_monitoring_failed", extra={"error_type": type(exc).__name__})
