"""The sole mutation boundary for agent-proposed changes."""

from hashlib import sha256
from time import monotonic

from pydantic import AliasChoices, Field, ValidationError

from haqmera.automation.integrations import diary_store
from haqmera.automation.proposals import DiaryProposal, ReminderSchedule
from haqmera.automation.reminders import next_occurrence
from haqmera.core.interfaces import Principal, Repository
from haqmera.observability.tracing import activity_span
from haqmera.runtime.approval import current_approval, profile_revision
from haqmera.runtime.errors import (
    ConfirmationExpired,
    ConsentRequired,
    Forbidden,
    InvalidRequest,
    NotFound,
    RuntimeFailure,
    Unavailable,
)
from haqmera.runtime.writes import store_approved_profile_patch, store_profile_patch, store_wage
from haqmera.schemas.common import (
    ErrorCode,
    ExecutionStatus,
    Intent,
    Language,
    Script,
    StrictModel,
    utcnow,
)
from haqmera.schemas.diary import DiaryRecord, Reminder
from haqmera.schemas.domain import ProfilePatch, WageEntryDraft
from haqmera.schemas.envelope import AgentResult, ProposedStateChange, StateChangeKind, ToolReceipt
from haqmera.security.consent import Consent, allows
from haqmera.storage.records import DEFAULT_EMPLOYMENT_ID, encode, is_expired


class LanguageChange(StrictModel):
    preferred_language: Language = Field(validation_alias=AliasChoices("language", "preferred_language"))
    preferred_script: Script | None = Field(default=None, validation_alias=AliasChoices("script", "preferred_script"))


_CHANGE_META = {
    StateChangeKind.PROFILE_UPDATE: ("PersonalAssistantAgent", Intent.PROFILE_UPDATE, "patch_profile"),
    StateChangeKind.LANGUAGE_SET: ("PersonalAssistantAgent", Intent.LANGUAGE_SELECTION, "set_language"),
    StateChangeKind.WAGE_RECORD_CREATE: ("PersonalAssistantAgent", Intent.DAILY_WAGE_RECORD, "create_wage_entry"),
    StateChangeKind.DIARY_RECORD_CREATE: ("PersonalAssistantAgent", Intent.ATTENDANCE_RECORD, "create_diary_record"),
    StateChangeKind.REMINDER_SET: ("PersonalAssistantAgent", Intent.REMINDER_SETUP, "put_reminder"),
}


class DefaultStateChangeApplier:
    def __init__(self, repo: Repository) -> None:
        self.repo = repo

    def _require_approval(self, principal: Principal, change: ProposedStateChange, request_id: str) -> str:
        approval = current_approval.get()
        if (
            approval is None
            or approval.used
            or not approval.resolved_here
            or approval.pending.user_id != principal.user_id
            or approval.request_id != request_id
            or encode(approval.pending.change.model_dump(exclude={"requires_confirmation"}))
            != encode(change.model_dump(exclude={"requires_confirmation"}))
        ):
            raise Forbidden()
        if not approval.resumed and is_expired(approval.pending.expires_at):
            raise ConfirmationExpired()
        approval.used = True
        return approval.pending.confirmation_id

    async def _owns_job(self, user_id: str, employment_id: str, *, include_archived: bool = False) -> bool:
        job = await self.repo.get_doc(user_id, "employment", employment_id)
        if job is None and include_archived:
            job = await self.repo.get_doc(user_id, "archived_employment", employment_id)
        if job is not None:
            return job.get("user_id") == user_id
        if employment_id == DEFAULT_EMPLOYMENT_ID:
            store = diary_store(self.repo)
            if store is not None:
                return bool(await store.list_records(user_id, employment_id=employment_id, limit=1))
        return False

    async def _save_diary(self, user_id: str, proposal: DiaryProposal, confirmation_id: str) -> tuple[dict, list[str]]:
        store = diary_store(self.repo)
        if store is None:
            raise Unavailable()
        employment_id = proposal.records[0].employment_id
        if not await self._owns_job(user_id, employment_id, include_archived=True):
            raise NotFound()
        terms = [
            term
            for term in await store.list_terms(user_id, employment_id)
            if term.user_id == user_id and term.employment_id == employment_id
        ]
        now = utcnow()
        drafts = []
        for index, record in enumerate(proposal.records):
            day = record.work_date or record.payment_date
            if day is None:
                raise InvalidRequest()
            applicable = max(
                (
                    term
                    for term in terms
                    if term.effective_from <= day and (term.effective_to is None or day < term.effective_to)
                ),
                key=lambda term: (term.effective_from, term.created_at, term.terms_id),
                default=None,
            )
            key = f"confirmation:{confirmation_id}:{index}"
            drafts.append(
                DiaryRecord(
                    **record.model_dump(),
                    record_id=sha256(key.encode()).hexdigest(),
                    user_id=user_id,
                    idempotency_key=key,
                    terms_id=applicable.terms_id if applicable is not None else None,
                    source=proposal.source,
                    created_at=now,
                    updated_at=now,
                )
            )

        saved = await store.create_records(drafts) if len(drafts) > 1 else [await store.create_record(drafts[0])]
        records = [record.model_dump(mode="json", exclude={"user_id", "idempotency_key"}) for record, _ in saved]
        warnings = []
        try:
            from haqmera.monitoring.service import run_monitoring
        except ModuleNotFoundError as exc:
            if exc.name not in {"haqmera.monitoring", "haqmera.monitoring.service"}:
                raise
            return {"records": records}, warnings
        try:
            await run_monitoring(store, self.repo, user_id, trigger="record_created", employment_ids=[employment_id])
        except Exception:
            # The records have been committed and remain available for the scheduled monitoring pass.
            warnings.append("monitoring_pending")
        return {"records": records}, warnings

    async def _save_reminder(self, user_id: str, schedule: ReminderSchedule, confirmation_id: str) -> dict:
        store = diary_store(self.repo)
        if store is None:
            raise Unavailable()
        if schedule.employment_id is not None and not await self._owns_job(user_id, schedule.employment_id):
            raise NotFound()
        reminder_id = sha256(f"reminder:{confirmation_id}".encode()).hexdigest()
        if existing := await store.get_reminder(user_id, reminder_id):
            return {"reminder": existing.model_dump(mode="json", exclude={"user_id"})}
        now = utcnow()
        reminder = Reminder(
            **schedule.model_dump(),
            user_id=user_id,
            reminder_id=reminder_id,
            next_run_at=now,
            created_at=now,
            updated_at=now,
        )
        reminder.next_run_at = next_occurrence(reminder, now)
        saved = await store.put_reminder(reminder)
        return {"reminder": saved.model_dump(mode="json", exclude={"user_id"})}

    async def apply(self, principal: Principal, change: ProposedStateChange, *, request_id: str) -> AgentResult:
        agent, intent, tool = _CHANGE_META[change.kind]
        start = monotonic()
        language = Language.URDU
        receipt_status = "ok"
        code = None
        data = {}
        warnings: list[str] = []
        with activity_span("tool", tool=tool) as span:
            try:
                profile = await self.repo.get_profile(principal.user_id)
                if profile is not None:
                    language = profile.preferred_language
                if change.kind == StateChangeKind.LANGUAGE_SET:
                    selection = LanguageChange.model_validate(change.payload)
                    language = selection.preferred_language
                    patch = ProfilePatch(preferred_language=language, preferred_script=selection.preferred_script)
                    if change.requires_confirmation:
                        self._require_approval(principal, change, request_id)
                        saved = await store_approved_profile_patch(
                            self.repo, principal.user_id, patch, expected_version=None
                        )
                    else:
                        saved = await store_profile_patch(self.repo, principal.user_id, patch)
                    data = {"profile": saved.model_dump(mode="json")}
                elif change.kind == StateChangeKind.PROFILE_UPDATE:
                    patch = ProfilePatch.model_validate(change.payload)
                    self._require_approval(principal, change, request_id)
                    saved = await store_approved_profile_patch(
                        self.repo, principal.user_id, patch, expected_version=profile_revision(change.change_id)
                    )
                    data = {"profile": saved.model_dump(mode="json")}
                elif change.kind == StateChangeKind.DIARY_RECORD_CREATE:
                    proposal = DiaryProposal.model_validate(change.payload)
                    intent = proposal.intent
                    confirmation_id = self._require_approval(principal, change, request_id)
                    if not allows(profile, Consent.WAGE_RECORDS):
                        raise ConsentRequired()
                    data, warnings = await self._save_diary(principal.user_id, proposal, confirmation_id)
                elif change.kind == StateChangeKind.REMINDER_SET:
                    schedule = ReminderSchedule.model_validate(change.payload)
                    confirmation_id = self._require_approval(principal, change, request_id)
                    if not allows(profile, Consent.WAGE_RECORDS):
                        raise ConsentRequired()
                    data = await self._save_reminder(principal.user_id, schedule, confirmation_id)
                else:
                    draft = WageEntryDraft.model_validate(change.payload)
                    confirmation_id = self._require_approval(principal, change, request_id)
                    # Separate the agent replay namespace from direct wage writes.
                    entry = await store_wage(
                        self.repo,
                        principal.user_id,
                        draft,
                        key=f"confirmation:{confirmation_id}",
                        request_id=request_id,
                    )
                    data = {"entry": entry.model_dump(mode="json")}
            except ValidationError:
                code = InvalidRequest.error_code
                receipt_status = "error"
            except RuntimeFailure as exc:
                code = exc.error_code
                receipt_status = "denied" if isinstance(exc, Forbidden) else "error"
            span.set_attribute("tool.status", receipt_status)
        if code is None:
            status = ExecutionStatus.SUCCESS
            message = "Saved." if language == Language.ENGLISH else "محفوظ ہو گیا\u06d4"
        else:
            status = (
                ExecutionStatus.PERMISSION_DENIED
                if code in {ErrorCode.FORBIDDEN, ErrorCode.CONSENT_REQUIRED}
                else ExecutionStatus.FAILED
            )
            message = (
                "Could not save this change." if language == Language.ENGLISH else "تبدیلی محفوظ نہیں ہو سکی\u06d4"
            )
        return AgentResult(
            status=status,
            agent=agent,
            intent=intent,
            data=data,
            user_message=message,
            error_code=code,
            warnings=warnings,
            receipts=[ToolReceipt(tool=tool, status=receipt_status, duration_ms=(monotonic() - start) * 1000)],
        )
