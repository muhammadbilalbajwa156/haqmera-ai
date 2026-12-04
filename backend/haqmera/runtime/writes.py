"""Deterministic user writes shared by the HTTP and agent entry points."""

from haqmera.core.interfaces import Repository
from haqmera.runtime.approval import current_approval, journal_key
from haqmera.runtime.errors import Conflict, Forbidden, IdempotencyConflict
from haqmera.schemas.domain import ProfilePatch, WageEntry, WageEntryDraft, WorkerProfile
from haqmera.security.consent import Consent, check_profile_patch, require_consent
from haqmera.storage.diary import DiaryRepository, _Transaction
from haqmera.storage.firestore import FirestoreRepository
from haqmera.storage.local import LocalDevRepository
from haqmera.storage.records import key_digest, with_patch, with_version


def check_wage_replay(entry: WageEntry, draft: WageEntryDraft) -> WageEntry:
    existing_draft = WageEntryDraft.model_validate(entry.model_dump(include=set(WageEntryDraft.model_fields)))
    if existing_draft != draft:
        raise IdempotencyConflict()
    return entry


async def store_wage(
    repo: Repository,
    user_id: str,
    draft: WageEntryDraft,
    *,
    key: str,
    request_id: str,
) -> WageEntry:
    entry = WageEntry(
        **draft.model_dump(),
        user_id=user_id,
        entry_id=key_digest(key),
        source_request_id=request_id,
        idempotency_key=key,
    )
    create = getattr(repo, "create_consented_wage_entry", None)
    if create is None:
        # Frozen Protocol fakes can still exercise the same deterministic path.
        await require_consent(repo, user_id, Consent.WAGE_RECORDS)
        create = repo.create_wage_entry
    stored, _ = await create(entry)
    return check_wage_replay(stored, draft)


async def store_profile_patch(
    repo: Repository, user_id: str, patch: ProfilePatch, *, expected_version: int | None = None
) -> WorkerProfile:
    for _ in range(5):
        existing = await repo.get_profile(user_id)
        current = existing if existing is not None else WorkerProfile(user_id=user_id)
        if expected_version is not None and current.version != expected_version:
            raise Conflict()
        check_profile_patch(current, patch)
        try:
            return await repo.upsert_profile(with_patch(current, patch), expected_version=current.version)
        except Conflict:
            if expected_version is not None:
                raise
    raise Conflict()


async def store_approved_profile_patch(
    repo: Repository, user_id: str, patch: ProfilePatch, *, expected_version: int | None
) -> WorkerProfile:
    approval = current_approval.get()
    if approval is None or not approval.used or approval.pending.user_id != user_id:
        raise Forbidden()
    if not isinstance(repo, FirestoreRepository | LocalDevRepository):
        return await store_profile_patch(repo, user_id, patch, expected_version=expected_version)

    confirmation_id = approval.pending.confirmation_id
    key = journal_key(approval.pending)

    async def commit(tx: _Transaction) -> WorkerProfile:
        row = await tx.read("confirmations", confirmation_id)
        if key is None or row is None or not row.get("resolved") or row.get("approved_operation") != key:
            raise Forbidden()
        if receipt := row.get("approved_profile"):
            return WorkerProfile.model_validate(receipt)
        raw = await tx.read("profile", "current")
        profile = WorkerProfile.model_validate(raw) if raw is not None else WorkerProfile(user_id=user_id)
        if expected_version is not None and profile.version != expected_version:
            raise Conflict()
        check_profile_patch(profile, patch)
        updated = with_version(with_patch(profile, patch), profile.version + 1)
        tx.write("profile", "current", updated)
        tx.write("confirmations", confirmation_id, {**row, "approved_profile": updated.model_dump(mode="json")})
        return updated

    return await DiaryRepository(repo)._atomic(user_id, commit)


async def set_consents(repo: Repository, user_id: str, consents: dict[Consent, bool]) -> WorkerProfile:
    for _ in range(5):
        existing = await repo.get_profile(user_id)
        current = existing if existing is not None else WorkerProfile(user_id=user_id)
        version = current.version
        current.consents = {**current.consents, **{category.value: allowed for category, allowed in consents.items()}}
        try:
            return await repo.upsert_profile(current, expected_version=version)
        except Conflict:
            continue
    raise Conflict()
