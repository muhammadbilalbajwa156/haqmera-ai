"""Account data rights: export everything, delete everything (data + sign-in account), log out everywhere,
and a task-scoped memory view. Deletion is irreversible and therefore requires an explicit confirmation phrase.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol

from pydantic import ValidationError

from haqmera.agents.diary import proposal_summary, record_readback, reminder_readback
from haqmera.agents.wage import wage_confirmation_summary
from haqmera.assistant import store
from haqmera.assistant.employment import list_employment
from haqmera.assistant.preferences import get_preferences
from haqmera.automation.proposals import DiaryProposal, ReminderSchedule
from haqmera.core.interfaces import Principal, Repository
from haqmera.core.localization import Locale, language_name, tr
from haqmera.core.phase3 import ObjectStore
from haqmera.runtime.errors import AuthUnavailable, Forbidden, InvalidRequest, Unavailable
from haqmera.schemas.assistant import AccountDeletionResult, AccountExport, MemoryCategory
from haqmera.schemas.common import Language
from haqmera.schemas.domain import WageEntryDraft
from haqmera.schemas.envelope import PendingConfirmation, StateChangeKind
from haqmera.security.consent import Consent, allows
from haqmera.storage.objects import user_prefix

DELETE_CONFIRMATION = "DELETE MY ACCOUNT"


class ProtectedDemoAccount(Forbidden):
    def __init__(self, locale: Locale) -> None:
        self.message = {
            "ur": (
                "یہ سب کا مشترکہ ڈیمو اکاؤنٹ ہے، اس لیے اسے حذف نہیں کر سکتے۔ "
                "حذف کرنے کی آزمائش کے لیے اپنا اکاؤنٹ بنائیں۔"
            ),
            "ur-roman": (
                "Yeh sab ka mushtarka demo account hai, is liye ise mita nahi sakte. "
                "Azmane ke liye apna account banayein."
            ),
            "pa": "ایہہ سانجھا ڈیمو اکاؤنٹ اے، ایس لئی ایہہ مٹا نئیں سکدے۔ مٹا کے ویکھن لئی اپنا اکاؤنٹ بناؤ۔",
            "en": "This is the shared demo account, so it cannot be deleted. Create your own account to try deletion.",
        }[locale.key]
        super().__init__()


class AccountDeletionRepository(Protocol):
    async def start_account_deletion(self, uid: str, *, remove_sign_in: bool | None = None) -> None: ...
    async def get_account_deletion(self, uid: str) -> dict[str, Any] | None: ...
    async def replace_account_deletion(self, uid: str, previous: dict[str, Any], updated: dict[str, Any]) -> bool: ...
    async def list_user_collections(self, uid: str) -> list[str]: ...
    async def delete_user(self, uid: str) -> list[str]: ...


class SignInDeletion(Protocol):
    async def delete_account(self, uid: str) -> bool: ...


# Category -> where it lives. Only these are ever returned, and only the ones a task asks for.
_CATEGORY_SOURCES: dict[MemoryCategory, tuple[str, ...]] = {
    MemoryCategory.PERSONAL_PROFILE: ("profile",),
    MemoryCategory.EMPLOYMENT_PROFILES: ("employment",),
    MemoryCategory.LANGUAGE_PREFERENCES: ("preferences",),
    MemoryCategory.ACCESSIBILITY_PREFERENCES: ("preferences",),
    MemoryCategory.ONBOARDING_PROGRESS: ("onboarding",),
    MemoryCategory.CONVERSATION_SUMMARIES: ("sessions",),
    MemoryCategory.CONFIRMED_FACTS: ("facts",),
    MemoryCategory.PENDING_ACTIONS: ("confirmations",),
    MemoryCategory.RECENT_ACTIVITY: ("activity",),
}


async def export_account(repo: Repository, principal: Principal) -> AccountExport:
    data = await repo.export_user(principal.user_id)
    await store.record_activity(repo, principal.user_id, "data_exported")
    return AccountExport(user_id=principal.user_id, data=data)


async def delete_account(
    repo: AccountDeletionRepository,
    objects: ObjectStore,
    principal: Principal,
    confirmation: str,
    firebase: SignInDeletion | None,
) -> AccountDeletionResult:
    if confirmation != DELETE_CONFIRMATION:  # exact phrase: irreversible action
        raise InvalidRequest()
    uid = principal.user_id
    await repo.start_account_deletion(uid, remove_sign_in=principal.auth_provider == "firebase")
    return await resume_account_deletion(repo, objects, uid, firebase)


async def _delete_account_objects(objects: ObjectStore, uid: str) -> None:
    for category in ("evidence", "reports"):
        await objects.delete_prefix(user_prefix(category, uid))


async def resume_account_deletion(
    repo: AccountDeletionRepository,
    objects: ObjectStore,
    uid: str,
    firebase: SignInDeletion | None,
    *,
    scheduled: bool = False,
) -> AccountDeletionResult:
    while job := await repo.get_account_deletion(uid):
        phase = job.get("phase", "objects")  # Legacy pending fences only have a cleanup deadline.
        if phase == "done":
            if scheduled and "cleanup_after" in job:
                # A publisher in another replica may have been uploading when the fence was created.
                await _delete_account_objects(objects, uid)
                compact = {
                    "phase": "done",
                    "deleted": True,
                    "deleted_collections": job["deleted_collections"],
                    "auth_account_deleted": job["auth_account_deleted"],
                }
                if not await repo.replace_account_deletion(uid, job, compact):
                    continue
            note = "HaqMera removed the account's records from its active database and private object storage."
            if job["auth_account_deleted"]:
                note += " The Firebase sign-in account is gone."
            return AccountDeletionResult(
                deleted_collections=job["deleted_collections"],
                auth_account_deleted=job["auth_account_deleted"],
                note=note,
            )

        updated = dict(job)
        remove_sign_in = job.get("remove_sign_in")
        if remove_sign_in is None:
            remove_sign_in = firebase is not None
            updated["remove_sign_in"] = remove_sign_in
        if phase == "objects":
            await _delete_account_objects(objects, uid)
            updated["phase"] = "firestore"
        elif phase == "firestore":
            if "deleted_collections" not in job:
                updated["deleted_collections"] = await repo.list_user_collections(uid)
            else:
                await repo.delete_user(uid)
                updated["phase"] = "sign_in"
        elif phase == "sign_in":
            if remove_sign_in:
                if firebase is None:
                    raise AuthUnavailable()
                await firebase.delete_account(uid)  # Success includes Firebase reporting the UID is already absent.
            updated.update(phase="done", deleted=True, auth_account_deleted=remove_sign_in)
        else:
            raise Unavailable()
        # A stale runner cannot overwrite another replica's checkpoint. Effects can safely be retried.
        await repo.replace_account_deletion(uid, job, updated)
    raise Unavailable()


def deletion_due(job: dict[str, Any], now: datetime) -> bool:
    due = job.get("cleanup_after")
    if isinstance(due, str):
        due = datetime.fromisoformat(due)
    return due is not None and due <= now


def _pending_view(pending: PendingConfirmation, locale: Locale, jobs: dict[str, str]) -> dict[str, Any]:
    data = pending.model_dump(mode="json")
    if locale == Locale(pending.reply_language, pending.reply_script):
        return data
    kind, payload = pending.change.kind, pending.change.payload
    try:
        match kind:
            case StateChangeKind.WAGE_RECORD_CREATE:
                summary = wage_confirmation_summary(WageEntryDraft.model_validate(payload), locale)
            case StateChangeKind.PROFILE_UPDATE:
                name = payload.get("display_name")
                summary = tr(locale, "profile_confirm_name", name=name) if name else tr(locale, "profile_confirm")
            case StateChangeKind.LANGUAGE_SET:
                target = Language(payload["preferred_language"])
                summary = tr(locale, "language_confirm", language=language_name(locale, target))
            case StateChangeKind.DIARY_RECORD_CREATE:
                proposal = DiaryProposal.model_validate(payload)
                employment_id = proposal.records[0].employment_id
                details = record_readback(proposal.records, jobs.get(employment_id or ""), locale)
                summary = proposal_summary(kind, details, locale)
            case StateChangeKind.REMINDER_SET:
                schedule = ReminderSchedule.model_validate(payload)
                details = reminder_readback(schedule, jobs.get(schedule.employment_id or ""), locale)
                summary = proposal_summary(kind, details, locale)
    except (KeyError, ValidationError, ValueError):
        # A legacy proposal must retain the saved readback if its structured details are unavailable.
        return data
    data["change"]["summary_for_user"] = summary[:400]
    return data


async def _pending_views(repo: Repository, principal: Principal) -> list[dict[str, Any]]:
    pending = await repo.list_pending_confirmations(principal.user_id)
    if not pending:
        return []
    preferences = await get_preferences(repo, principal.user_id)
    locale = Locale(preferences.language, preferences.script)
    jobs = {}
    if any(
        Locale(item.reply_language, item.reply_script) != locale
        and item.change.kind in {StateChangeKind.DIARY_RECORD_CREATE, StateChangeKind.REMINDER_SET}
        for item in pending
    ):
        jobs = {
            job.employment_id: name
            for job in await list_employment(repo, principal, include_legacy_diary=False)
            if (name := job.employer_name or job.occupation)
        }
    return [_pending_view(item, locale, jobs) for item in pending]


async def memory_view(repo: Repository, principal: Principal, categories: list[MemoryCategory]) -> dict[str, Any]:
    """Task-relevant memory only: the caller names the categories; nothing else is read."""
    out: dict[str, Any] = {}
    for category in dict.fromkeys(categories):
        sources = _CATEGORY_SOURCES[category]
        if sources == ("profile",):
            profile = await repo.get_profile(principal.user_id)
            out[category.value] = profile.model_dump(mode="json") if profile else None
        elif sources == ("confirmations",):
            out[category.value] = await _pending_views(repo, principal)
        elif sources == ("sessions",):
            profile = await repo.get_profile(principal.user_id)
            sessions = (
                await repo.list_docs(principal.user_id, "sessions", limit=20)
                if allows(profile, Consent.CONVERSATION_HISTORY)
                else []
            )
            out[category.value] = [  # summaries only — never message text
                {
                    "summary": s.get("history_summary", ""),
                    "intents": s.get("history_intents", []),
                    "updated_at": s.get("updated_at"),
                }
                for s in sessions
                if s.get("history_summary")
            ]
        else:
            docs = await repo.list_docs(principal.user_id, sources[0], limit=20)
            if sources[0] == "facts":
                docs = [d for d in docs if not d.get("superseded_by")]
            out[category.value] = docs
    return out
