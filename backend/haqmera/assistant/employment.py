"""Atomic employment changes and their Phase 1 profile mirror."""

from collections.abc import Awaitable, Callable
from datetime import date
from uuid import uuid4

from pydantic import ValidationError

from haqmera.assistant import store
from haqmera.core.interfaces import Principal, Repository
from haqmera.runtime.errors import Conflict, ConsentRequired, InvalidRequest, NotFound, Unavailable
from haqmera.schemas.assistant import EmploymentDetails, EmploymentPatch, EmploymentProfile, EmploymentStatus
from haqmera.schemas.common import pakistan_today, utcnow
from haqmera.schemas.diary import EmploymentTerms, PayArrangement
from haqmera.schemas.domain import EmploymentInfo, ProfilePatch, WorkerProfile
from haqmera.security.consent import Consent, allows, check_profile_patch
from haqmera.storage.diary import DiaryRepository, _Transaction
from haqmera.storage.records import DEFAULT_EMPLOYMENT_ID, key_digest, with_patch, with_version


def _owned_jobs(docs: list[dict], user_id: str) -> list[EmploymentProfile]:
    return sorted(
        (EmploymentProfile.model_validate(doc) for doc in docs if doc.get("user_id") == user_id),
        key=lambda job: (not job.is_primary, job.created_at, job.employment_id),
    )


async def list_employment(
    repo: Repository, principal: Principal, *, include_legacy_diary: bool = True
) -> list[EmploymentProfile]:
    uid = principal.user_id
    jobs = _owned_jobs(await repo.list_docs(uid, "employment", limit=20), uid)
    if not jobs and include_legacy_diary:
        # Give existing pre-profile diary records a stable job scope in the greeting and job picker.
        diary = DiaryRepository(getattr(repo, "diary_backend", repo))
        records = await diary.list_records(uid, employment_id=DEFAULT_EMPLOYMENT_ID, limit=1)
        if records:
            return [
                EmploymentProfile(
                    user_id=uid,
                    employment_id=DEFAULT_EMPLOYMENT_ID,
                    created_at=records[0].created_at,
                    updated_at=records[0].created_at,
                )
            ]
    return jobs


def _terms(record: EmploymentProfile, effective_from: date) -> EmploymentTerms | None:
    if record.wage_amount_pkr is None or record.wage_period is None:
        return None
    arrangement = (
        PayArrangement.PIECE_RATE if record.employment_type == "piece_rate" else PayArrangement(record.wage_period)
    )
    holidays = record.weekly_holidays
    return EmploymentTerms(
        terms_id=key_digest(f"employment:{record.employment_id}:{effective_from}"),
        user_id=record.user_id,
        employment_id=record.employment_id,
        effective_from=effective_from,
        arrangement=arrangement,
        rate_pkr=record.wage_amount_pkr,
        standard_hours_per_day=record.hours_per_day,
        working_days_per_week=7 - len(holidays) if holidays is not None and len(holidays) < 7 else None,
        weekly_holidays=holidays or [],
        overtime_multiplier=record.overtime_multiplier,
        overtime_rule_source="worker_contract" if record.overtime_multiplier is not None else "unknown",
        source="onboarding" if record.source == "onboarding" else "employment_profile",
    )


async def _bootstrap_terms(diary: DiaryRepository, tx: _Transaction, record: EmploymentProfile) -> None:
    job = record.employment_id
    terms = _terms(record, record.start_date or pakistan_today())
    if (
        terms is not None
        and await tx.read("sync", f"terms-{job}") is None
        and await tx.find("terms", "employment_id", job) is None
    ):
        await diary.stage_terms(tx, terms)


async def _profile(tx: _Transaction, uid: str, *, consents: dict[Consent, bool] | None = None) -> WorkerProfile:
    row = await tx.read("profile", "current")
    profile = WorkerProfile.model_validate(row) if row is not None else WorkerProfile(user_id=uid)
    if consents:
        profile.consents = {**profile.consents, **{key.value: granted for key, granted in consents.items()}}
    if not allows(profile, Consent.EMPLOYMENT_DETAILS):
        raise ConsentRequired()
    return profile


def _mirror(tx: _Transaction, profile: WorkerProfile, record: EmploymentProfile, patch: ProfilePatch) -> None:
    from haqmera.assistant.onboarding import mirror_to_profile

    changes = patch.model_copy(update={"employment": mirror_to_profile(record)})
    check_profile_patch(profile, changes)
    tx.write("profile", "current", with_version(with_patch(profile, changes), profile.version + 1))


async def save_employment(
    repo: Repository,
    principal: Principal,
    details: EmploymentDetails,
    *,
    onboarding_profile: ProfilePatch | None = None,
    stage_onboarding: Callable[[_Transaction], Awaitable[None]] | None = None,
    onboarding_consents: dict[Consent, bool] | None = None,
) -> EmploymentProfile:
    uid = principal.user_id
    diary = DiaryRepository(getattr(repo, "diary_backend", repo))
    new_id = f"job-{uuid4().hex[:16]}"

    async def apply(tx: _Transaction) -> EmploymentProfile:
        profile = await _profile(tx, uid, consents=onboarding_consents)
        jobs = _owned_jobs(await tx.list("employment"), uid)
        primary = next((job for job in jobs if job.is_primary), None)
        previous = primary if onboarding_profile is not None else None
        if previous is None and len(jobs) >= 10:
            raise InvalidRequest()
        job_id = previous.employment_id if previous else new_id
        if not jobs and await tx.read("archived_employment", DEFAULT_EMPLOYMENT_ID) is None:
            for collection in ("diary", "wages", "terms"):
                if await tx.find(collection, "employment_id", DEFAULT_EMPLOYMENT_ID):
                    job_id = DEFAULT_EMPLOYMENT_ID
                    break
        record = EmploymentProfile(
            **details.model_dump(),
            employment_id=job_id,
            user_id=uid,
            is_primary=primary is None or previous is not None,
            source="onboarding" if onboarding_profile is not None else "user_edit",
            version=previous.version + 1 if previous else 0,
            created_at=previous.created_at if previous else utcnow(),
        )
        tx.write("employment", job_id, record)
        if record.is_primary:
            tx.write("sync", "employment-primary", {"employment_id": job_id})
            _mirror(tx, profile, record, onboarding_profile or ProfilePatch())
        if stage_onboarding is not None:
            await stage_onboarding(tx)
        await _bootstrap_terms(diary, tx, record)
        await diary.stage_monitoring(tx, uid, job_id)
        return record

    return await diary._atomic(uid, apply)


async def _record_saved(repo: Repository, uid: str) -> None:
    try:
        await store.record_activity(repo, uid, "employment_saved")
    except (Unavailable, NotFound):
        pass  # Activity storage does not change a committed employment write.


async def create_employment(repo: Repository, principal: Principal, details: EmploymentDetails) -> EmploymentProfile:
    result = await save_employment(repo, principal, details)
    await _record_saved(repo, principal.user_id)
    return result


async def delete_employment(repo: Repository, principal: Principal, employment_id: str) -> None:
    uid = principal.user_id
    diary = DiaryRepository(getattr(repo, "diary_backend", repo))

    async def apply(tx: _Transaction) -> None:
        row = await tx.read("employment", employment_id)
        if row is None or row.get("user_id") != uid:
            raise NotFound()
        current = EmploymentProfile.model_validate(row)
        if current.is_primary:
            raise Conflict()
        has_history = False
        for collection in ("diary", "wages", "terms"):
            if await tx.find(collection, "employment_id", employment_id) is not None:
                has_history = True
                break
        if has_history:
            archived = current.model_copy(
                update={
                    "status": EmploymentStatus.ENDED,
                    "updated_at": utcnow(),
                    "version": current.version + 1,
                }
            )
            tx.write("archived_employment", employment_id, archived)
        else:
            tx.write("sync", f"removed-employment-{employment_id}", {})
        tx.delete("employment", employment_id)
        tx.delete("monitoring_deadlines", employment_id)

    await diary._atomic(uid, apply)
    await _record_saved(repo, uid)


async def patch_employment(
    repo: Repository, principal: Principal, employment_id: str, patch: EmploymentPatch, *, expected_version: int | None
) -> EmploymentProfile:
    uid = principal.user_id
    diary = DiaryRepository(getattr(repo, "diary_backend", repo))
    changes = patch.model_dump(exclude_unset=True)

    async def apply(tx: _Transaction) -> EmploymentProfile:
        profile = await _profile(tx, uid)
        row = await tx.read("employment", employment_id)
        if row is None or row.get("user_id") != uid:
            raise NotFound()
        current = EmploymentProfile.model_validate(row)
        if expected_version is not None and current.version != expected_version:
            raise Conflict()
        try:
            updated = EmploymentProfile.model_validate(
                {
                    **current.model_dump(),
                    **changes,
                    "updated_at": utcnow(),
                    "version": current.version + 1,
                    "source": "user_edit",
                }
            )
        except ValidationError:
            raise InvalidRequest() from None
        if updated.is_primary:
            if not current.is_primary:
                for other in _owned_jobs(await tx.list("employment"), uid):
                    if other.employment_id != employment_id and other.is_primary:
                        tx.write(
                            "employment",
                            other.employment_id,
                            other.model_copy(
                                update={
                                    "is_primary": False,
                                    "version": other.version + 1,
                                    "updated_at": updated.updated_at,
                                }
                            ),
                        )
            tx.write("sync", "employment-primary", {"employment_id": employment_id})
            _mirror(tx, profile, updated, ProfilePatch())
        elif current.is_primary:
            tx.delete("sync", "employment-primary")
            tx.write(
                "profile",
                "current",
                with_version(profile.model_copy(update={"employment": EmploymentInfo()}), profile.version + 1),
            )
        tx.write("employment", employment_id, updated)
        await _bootstrap_terms(diary, tx, updated)
        await diary.stage_monitoring(tx, uid, employment_id)
        return updated

    updated = await diary._atomic(uid, apply)
    await _record_saved(repo, uid)
    return updated
