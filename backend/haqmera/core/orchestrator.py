"""The authenticated, deterministic authority for HaqMera agent execution."""

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from hashlib import sha256
from json import dumps
from time import perf_counter
from typing import Any

from pydantic import ValidationError

from haqmera.agents.diary import DIARY_TOOLS, _clarify, saved_copy, uses_diary
from haqmera.agents.help_nearby import HELP_NEARBY_TOOL
from haqmera.agents.registry import AgentRegistry, default_registry
from haqmera.agents.rights_resolution import CONTRACT_REQUIRED, RIGHTS_INTENTS, RIGHTS_TOOLS
from haqmera.assistant.employment import list_employment
from haqmera.automation.copy3 import DIARY_PARTIAL_SAVE
from haqmera.automation.copy3 import pick as pick_phase3
from haqmera.automation.proposals import DiaryProposal, ReminderSchedule
from haqmera.config import Settings
from haqmera.core.confirmation import approval_scope
from haqmera.core.form_state import set_wage_form, wage_form_open
from haqmera.core.interfaces import AgentDeps, ExecutionContext, LLMClient, Principal, Repository, StateChangeApplier
from haqmera.core.localization import Locale, error_message, tr
from haqmera.core.policy import (
    CHANGE_INTENTS,
    CHANGE_TOOLS,
    INTENT_PERMISSIONS,
    MAX_STEPS,
    MUTATIONS,
    WAGE_READS,
    WORKER_PERMISSIONS,
    plan,
)
from haqmera.core.routing import detect_language, detect_script, fast_route, needs_session, route
from haqmera.ledger.engine import compute_ledger, pay_cycle_window, resolve_terms
from haqmera.models.budget import BudgetedModel
from haqmera.models.errors import RETRYABLE_MODEL_TURN_ERRORS, ModelError
from haqmera.observability.executions import ExecutionRecord
from haqmera.observability.tracing import SAFE_AGENT_NAMES, SAFE_MODELS, SAFE_TOOLS
from haqmera.runtime.approval import RECOVERABLE, SUBMISSION_KEYED, profile_revision
from haqmera.schemas.common import (
    DEFAULT_LANGUAGE,
    DEFAULT_SCRIPT,
    ErrorCode,
    ExecutionStatus,
    InputSource,
    Intent,
    Language,
    Script,
    pakistan_today,
    text_direction,
    utcnow,
)
from haqmera.schemas.domain import ProfilePatch, UIPreferences, WageEntryDraft, WorkerProfile
from haqmera.schemas.envelope import (
    AgentConfirmRequest,
    AgentMessageRequest,
    AgentMessageResponse,
    AgentResult,
    ExecutionBudget,
    ExecutionSummary,
    IntentCandidate,
    NextAction,
    PendingConfirmation,
    Permission,
    ProposedStateChange,
    RoutingDecision,
    StateChangeKind,
    TaskEnvelope,
    ToolReceipt,
)
from haqmera.schemas.registry import AgentRegistration
from haqmera.security.consent import Consent, allows
from haqmera.storage.diary import DiaryRepository
from haqmera.storage.records import DEFAULT_EMPLOYMENT_ID
from haqmera.tools.number_parser import normalize_text

_ROOT = "HaqMeraCore"
_WAGE_CONTEXT_FIELDS = frozenset({"pay_basis", "agreed_rate_pkr", "overtime_multiplier", "standard_hours_per_day"})
_CONTRACT_SESSION = "rights_contract_draft"
_LEDGER_CONTEXT_LIMIT = 250
_LEDGER_SUMMARY_FIELDS = {
    "period_start",
    "period_end",
    "status",
    "expected_pkr",
    "received_pkr",
    "outstanding_pkr",
    "overtime_hours",
    "hours_worked",
    "basis",
}
_NO_ERROR = {ExecutionStatus.SUCCESS, ExecutionStatus.PARTIAL_SUCCESS, ExecutionStatus.NEEDS_CONFIRMATION}


class CoreFailure(Exception):
    def __init__(self, code: ErrorCode) -> None:
        self.error_code = code
        super().__init__(code.value)


def _error_code(exc: Exception) -> ErrorCode:
    if isinstance(exc, TimeoutError):
        return ErrorCode.TIMEOUT
    code = getattr(exc, "error_code", None)
    if isinstance(code, ErrorCode):
        return code
    return ErrorCode.INTERNAL_ERROR


@dataclass(slots=True)
class RequestRun:
    principal: Principal
    session_id: str
    ctx: ExecutionContext
    preference: Language
    script: Script = DEFAULT_SCRIPT
    started: float = field(default_factory=perf_counter)
    intents: list[Intent] = field(default_factory=list)
    results: list[AgentResult] = field(default_factory=list)
    pending: PendingConfirmation | None = None
    profile: WorkerProfile | None = None
    ui: dict[str, Any] | None = None
    operation_confirmation_id: str | None = None
    submission_fingerprint: str | None = None
    rights_context_warnings: list[str] = field(default_factory=list)
    knowledge_matches: list[tuple[str, float]] = field(default_factory=list)
    diary_job: bool | None = None  # cached: does the worker own a saved HaqDiary job?

    @property
    def language(self) -> Locale:
        """Reply locale: (language, script). Every locale has full copy, so there is no silent fallback."""
        return Locale(self.preference, self.script)

    def fail(self, code: ErrorCode, *, status: ExecutionStatus | None = None, model_turn: bool = False) -> None:
        retry_model = model_turn and code in RETRYABLE_MODEL_TURN_ERRORS
        retryable = (
            retry_model
            or code == ErrorCode.STORAGE_UNAVAILABLE
            or (code != ErrorCode.INVALID_MODEL_OUTPUT and code in RETRYABLE_MODEL_TURN_ERRORS)
        )
        next_action = NextAction.RETRY_LATER if retryable else NextAction.NONE
        if status == ExecutionStatus.NEEDS_CLARIFICATION and not retry_model:
            next_action = NextAction.PROVIDE_INFO
        if code == ErrorCode.CONSENT_REQUIRED:
            next_action = NextAction.CONFIRM  # frontend shows the consent prompt, then the worker retries
        self.results.append(
            AgentResult(
                agent=_ROOT,
                intent=self.intents[-1] if self.intents else Intent.CLARIFICATION_REQUIRED,
                status=status
                or (
                    ExecutionStatus.PERMISSION_DENIED
                    if code in {ErrorCode.FORBIDDEN, ErrorCode.CONSENT_REQUIRED}
                    else ExecutionStatus.FAILED
                ),
                user_message=tr(self.language, "model_retry") if retry_model else error_message(self.language, code),
                error_code=code,
                next_action=next_action,
            )
        )


@dataclass(frozen=True, slots=True)
class ToolBudget:
    ctx: ExecutionContext
    allowed: frozenset[str]

    def charge_tool(self, name: str) -> None:
        if name not in self.allowed:
            raise CoreFailure(ErrorCode.FORBIDDEN)
        self.ctx.charge_tool(name)


class HaqMeraCore:
    def __init__(
        self,
        settings: Settings,
        repo: Repository,
        llm: LLMClient | None,
        applier: StateChangeApplier,
        *,
        registry: AgentRegistry | None = None,
    ) -> None:
        self.settings = settings
        self.repo = repo
        self.llm = llm
        self.applier = applier
        self.registry = registry if registry is not None else default_registry()

    def capabilities(self) -> list[AgentRegistration]:
        return self.registry.registrations()

    async def _load_profile(self, run: RequestRun) -> None:
        run.ctx.charge_tool("get_profile")
        profile = await self.repo.get_profile(run.principal.user_id)
        if profile is not None and profile.user_id != run.principal.user_id:
            raise CoreFailure(ErrorCode.FORBIDDEN)
        run.profile = profile
        if profile is not None:
            run.ui = profile.ui.model_dump(mode="json")
            if profile.language_confirmed:
                run.preference = profile.preferred_language
                run.script = profile.preferred_script

    def _model(self, run: RequestRun) -> LLMClient | None:
        return BudgetedModel(self.llm, run.ctx) if self.llm is not None else None

    async def handle_message(
        self, principal: Principal, request: AgentMessageRequest, ctx: ExecutionContext
    ) -> AgentMessageResponse:
        return await self._handle_message(principal, request, ctx)

    async def handle_rights_question(
        self, principal: Principal, request: AgentMessageRequest, ctx: ExecutionContext
    ) -> AgentMessageResponse:
        """Entry point for a question sent to the dedicated rights endpoint."""
        return await self._handle_message(principal, request, ctx, rights_only=True)

    async def _handle_message(
        self, principal: Principal, request: AgentMessageRequest, ctx: ExecutionContext, *, rights_only: bool = False
    ) -> AgentMessageResponse:
        text = (request.text or "").strip()
        detected = detect_language(text)
        run = RequestRun(
            principal,
            request.session_id,
            ctx,
            request.client_language or detected or DEFAULT_LANGUAGE,
            request.client_script or detect_script(text) or DEFAULT_SCRIPT,
        )
        try:
            if ctx.principal.user_id != principal.user_id:
                raise CoreFailure(ErrorCode.FORBIDDEN)
            async with asyncio.timeout(ctx.remaining_seconds()):
                await self._message(run, request, text, rights_only=rights_only)
        except Exception as exc:
            run.fail(_error_code(exc), model_turn=isinstance(exc, ModelError))
        return await self._finish(run)

    async def _message(
        self, run: RequestRun, request: AgentMessageRequest, text: str, *, rights_only: bool = False
    ) -> None:
        first_pass = fast_route(request, text)
        safety = first_pass is not None and first_pass.primary.intent == Intent.WORKER_SAFETY
        if safety:
            # Emergency guidance can be delivered without storage or tool capacity.
            try:
                async with asyncio.timeout(min(0.2, run.ctx.remaining_seconds() / 2)):
                    await self._load_profile(run)
            except Exception:  # noqa: S110 - no raw storage or auth exceptions in telemetry
                pass
        else:
            await self._load_profile(run)
        if request.client_operation_id is not None and not safety:
            run.operation_confirmation_id = sha256(f"submission:{request.client_operation_id}".encode()).hexdigest()
            raw_submission = dumps(request.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
            run.submission_fingerprint = sha256(raw_submission.encode()).hexdigest()
            run.ctx.charge_tool("get_confirmation")
            existing = await self.repo.get_confirmation(run.principal.user_id, run.operation_confirmation_id)
            if existing is not None:
                self._reuse_submission(run, existing)
                return
        session = None
        allow_history = allows(run.profile, Consent.CONVERSATION_HISTORY)
        if not rights_only and (
            (first_pass is None and (needs_session(text) or allow_history))
            or (request.action == Intent.EMPLOYMENT_CONTRACT and allow_history and not safety)
        ):
            run.ctx.charge_tool("get_session")
            session = await self.repo.get_session(run.principal.user_id, run.session_id)
        draft = self._contract_session(run, session) if allow_history else None
        next_field = self._contract_followup(text, draft) if first_pass is None else None
        if rights_only or next_field is not None:
            # The API already identifies the task. A pending draft also owns a short reply to its latest question.
            intent = Intent.LABOUR_RIGHTS if rights_only else Intent.EMPLOYMENT_CONTRACT
            decision = (
                first_pass
                if safety
                else RoutingDecision(
                    primary=IntentCandidate(intent=intent, confidence=1),
                    detected_language=detect_language(text),
                    detected_script=detect_script(text),
                    routed_by="deterministic",
                )
            )
            model_error = None
        else:
            decision, model_error = await route(
                request,
                text,
                run.preference,
                self.llm,
                session,
                history_limit=self.settings.history_max_messages if allow_history else 0,
                ctx=run.ctx,
                knowledge_matches=run.knowledge_matches,
                settings=self.settings,
            )
        if not (run.profile and run.profile.language_confirmed):
            if request.client_language is None:
                run.preference = decision.detected_language or run.preference
            if request.client_script is None:
                run.script = decision.detected_script or run.script
        if model_error is not None:
            run.intents.append(Intent.CLARIFICATION_REQUIRED)
            run.fail(
                model_error.error_code,
                model_turn=True,
                status=ExecutionStatus.NEEDS_CLARIFICATION
                if model_error.error_code == ErrorCode.INVALID_MODEL_OUTPUT
                else ExecutionStatus.FAILED,
            )
            return
        candidates = plan(decision)
        for candidate in candidates:
            if run.pending is not None and candidate.intent in run.pending.follow_up_intents:
                continue  # runs after the worker confirms the new record, so it includes that record
            await self._step(
                run,
                candidate,
                source=request.source,
                text=text,
                detected=decision.detected_language,
                explicit=request.action is not None and candidate.intent == request.action,
                contract_draft=draft,
                contract_followup=next_field,
                follow_up=[item.intent for item in candidates if item.intent in WAGE_READS]
                if candidate.intent == Intent.DAILY_WAGE_RECORD
                and not uses_diary(candidate.intent, candidate.extracted, text)
                else [],
            )
        if (
            len(run.results) == 1
            and run.results[0].intent == Intent.GENERAL_HELP
            and "knowledge" in run.results[0].data
        ):
            # The catalogue uses native script; keep the active language for text and playback.
            run.script = Script.NATIVE
        if allow_history and session is not None and decision.primary.intent == Intent.EMPLOYMENT_CONTRACT:
            result = next((item for item in run.results if item.intent == Intent.EMPLOYMENT_CONTRACT), None)
            if result is not None and result.status in {ExecutionStatus.SUCCESS, ExecutionStatus.NEEDS_CLARIFICATION}:
                await self._save_contract_session(run, session, result)
        if request.action == Intent.DAILY_WAGE_RECORD and run.results[0].missing_information == ["amount_received_pkr"]:
            await set_wage_form(
                self.repo,
                run.ctx,
                run.session_id,
                ttl_seconds=self.settings.confirmation_ttl_seconds,
            )
        elif session is not None and wage_form_open(session) and run.pending is not None:
            try:
                await set_wage_form(
                    self.repo,
                    run.ctx,
                    run.session_id,
                    ttl_seconds=self.settings.confirmation_ttl_seconds,
                    close_snapshot=session,
                )
            except Exception:  # noqa: S110 - retain the saved confirmation if session metadata cannot be updated
                pass

    @staticmethod
    def _contract_session(run: RequestRun, session: dict[str, Any] | None) -> dict[str, Any] | None:
        draft = (session or {}).get(_CONTRACT_SESSION)
        if (
            not isinstance(draft, dict)
            or draft.get("user_id") != run.principal.user_id
            or draft.get("next") not in CONTRACT_REQUIRED
            or not isinstance(draft.get("fields"), dict)
        ):
            return None
        try:
            return draft if datetime.fromisoformat(draft["expires_at"]) > utcnow() else None
        except (KeyError, TypeError, ValueError):
            return None

    @staticmethod
    def _contract_followup(text: str, draft: dict[str, Any] | None) -> str | None:
        if draft is None:
            return None
        normalized = normalize_text(text).strip(".!۔")
        if normalized in {"cancel", "stop", "rehne dein", "بس", "رہنے دیں", "چھڈ دیو"}:
            return "cancel"
        if normalized and len(normalized.split()) <= 6 and not any(mark in text for mark in "?؟"):
            return draft["next"]
        return None

    async def _save_contract_session(self, run: RequestRun, session: dict[str, Any], result: AgentResult) -> None:
        if (update := getattr(self.repo, "update_session", None)) is None:
            return
        body = result.data.get("draft")
        pending = (
            {
                "user_id": run.principal.user_id,
                "next": result.missing_information[0],
                "fields": body["fields"],
                "expires_at": (utcnow() + timedelta(seconds=self.settings.confirmation_ttl_seconds)).isoformat(),
            }
            if result.missing_information and isinstance(body, dict)
            else None
        )

        def change(current: dict[str, Any]) -> dict[str, Any]:
            if current.get(_CONTRACT_SESSION) != session.get(_CONTRACT_SESSION):
                return current
            if pending is None:
                return {key: val for key, val in current.items() if key != _CONTRACT_SESSION}
            return {**current, _CONTRACT_SESSION: pending}

        def without_history(current: dict[str, Any]) -> dict[str, Any]:
            current.pop(_CONTRACT_SESSION, None)
            return current

        try:
            run.ctx.charge_tool("update_session")
            await update(run.principal.user_id, run.session_id, change, without_history=without_history)
        except Exception:
            # Client-carried prefill stays available if optional conversation memory cannot be written.
            result.warnings.append("draft_session_unavailable")

    async def _personalize_rights(
        self, run: RequestRun, intent: Intent, context: dict[str, Any], *, include_ledger: bool
    ) -> None:
        worker: dict[str, Any] = {}
        contract: dict[str, Any] = {}
        profile = run.profile
        if profile is None:
            return
        if intent == Intent.EMPLOYMENT_CONTRACT and allows(profile, Consent.PROFILE_DETAILS):
            contract["worker_name"] = profile.display_name
        context["contract_prefill"] = contract
        context["worker_context"] = worker
        if not allows(profile, Consent.EMPLOYMENT_DETAILS):
            return

        employment = profile.employment
        worker.update(province=employment.province, occupation=employment.occupation)
        if intent in {Intent.SUPPORT_CENTRE_SEARCH, Intent.NAVIGATION}:
            return

        uid = run.principal.user_id
        target = DEFAULT_EMPLOYMENT_ID
        try:
            run.ctx.charge_tool("list_employment")
            jobs = await list_employment(self.repo, run.principal)
            job = next((item for item in jobs if item.user_id == uid and item.is_primary), None)
            if job is not None:
                target = job.employment_id
                worker.update(
                    province=job.province or employment.province,
                    occupation=job.occupation or employment.occupation,
                    employment_type=job.employment_type,
                )
            if intent == Intent.EMPLOYMENT_CONTRACT:
                contract.update(
                    job_title=worker["occupation"],
                    occupation=worker["occupation"],
                    work_location=(job.district if job else None) or employment.city,
                    employer_name=(job.employer_name if job else None) or employment.employer_name,
                    pay_arrangement=(job.wage_period if job else None) or employment.pay_basis,
                    rate_pkr=(job.wage_amount_pkr if job else None) or employment.agreed_rate_pkr,
                    hours_per_day=(job.hours_per_day if job else None) or employment.standard_hours_per_day,
                    payment_schedule=job.payment_schedule if job else None,
                    start_date=(job.start_date if job else None) or employment.start_date,
                )
                context["contract_employment_id"] = job.employment_id if job else None

            store = DiaryRepository(getattr(self.repo, "diary_backend", self.repo))
            run.ctx.charge_tool("list_terms")
            terms = [
                term
                for term in await store.list_terms(uid, target)
                if (term.user_id, term.employment_id) == (uid, target)
            ]
            today = pakistan_today()
            term = resolve_terms(terms, today)
            if term is not None:
                worker["terms"] = term.model_dump(
                    mode="json",
                    include={
                        "arrangement",
                        "rate_pkr",
                        "standard_hours_per_day",
                        "working_days_per_week",
                        "overtime_multiplier",
                        "payday_day_of_month",
                        "payday_weekday",
                        "effective_from",
                    },
                )
                contract.update(pay_arrangement=term.arrangement, rate_pkr=term.rate_pkr)
                if term.standard_hours_per_day is not None:
                    contract["hours_per_day"] = term.standard_hours_per_day
            if (
                include_ledger
                and allows(profile, Consent.WAGE_RECORDS)
                and self.settings.max_tool_calls_per_request - run.ctx.snapshot()["tool_calls"] >= 4
            ):
                await self._add_ledger_context(run, store, target, terms, today, worker)
        except Exception as exc:
            if _error_code(exc) in {ErrorCode.TIMEOUT, ErrorCode.BUDGET_EXCEEDED, ErrorCode.FORBIDDEN}:
                raise
            run.rights_context_warnings.append("employment_context_unavailable")

    async def _add_ledger_context(self, run, store, job, terms, today, worker) -> None:
        uid = run.principal.user_id
        start = today.replace(day=1)
        low, high = pay_cycle_window(start, today, terms, today)
        limit = _LEDGER_CONTEXT_LIMIT + 1
        for tool in ("list_diary_records", "list_allocatable_records", "list_wage_entries"):
            run.ctx.charge_tool(tool)
        dated, allocatable, wages = await asyncio.gather(
            store.list_records(uid, employment_id=job, start=low, end=high, limit=limit),
            store.list_allocatable_records(uid, job, low, high, limit=limit),
            self.repo.list_wage_entries(uid, start=low, end=high, limit=limit),
        )
        records = {row.record_id: row for row in dated + allocatable if (row.user_id, row.employment_id) == (uid, job)}
        if max(len(dated), len(allocatable), len(records), len(wages)) >= limit:
            run.rights_context_warnings.append("ledger_context_incomplete")
            return
        wages = [row for row in wages if row.user_id == uid and (row.employment_id or job) == job]
        ledger = compute_ledger(
            uid, job, start, today, terms=terms, records=list(records.values()), wage_entries=wages, today=today
        )
        if records or wages:
            worker["ledger_summary"] = ledger.model_dump(mode="json", include=_LEDGER_SUMMARY_FIELDS)

    async def _has_diary_job(self, run: RequestRun) -> bool:
        if run.diary_job is None:
            # Best effort: when the job lookup is unavailable or the tool budget is tight, keep the existing path.
            snapshot = run.ctx.snapshot()
            if self.settings.max_tool_calls_per_request - int(snapshot.get("tool_calls", 0)) < 4:
                run.diary_job = False
                return False
            try:
                run.ctx.charge_tool("list_employment")
                jobs = await list_employment(self.repo, run.principal)
                run.diary_job = any(job.user_id == run.principal.user_id for job in jobs)
            except Exception as exc:
                if _error_code(exc) in {ErrorCode.TIMEOUT, ErrorCode.BUDGET_EXCEEDED}:
                    raise
                run.diary_job = False
        return run.diary_job

    async def _step(
        self,
        run: RequestRun,
        candidate: IntentCandidate,
        *,
        source: InputSource,
        text: str = "",
        detected: Language | None = None,
        explicit: bool = False,
        contract_draft: dict[str, Any] | None = None,
        contract_followup: str | None = None,
        follow_up: list[Intent] | None = None,
        confirmed_change_id: str | None = None,
    ) -> None:
        intent = candidate.intent
        if (
            intent == Intent.DAILY_WAGE_RECORD
            and not explicit
            and not uses_diary(intent, candidate.extracted, text)
            and await self._has_diary_job(run)
        ):
            # A worker with a saved job keeps one ledger: payments go to HaqDiary whatever language or slot shape
            # the router produced (live E2E found English voice wages landing in the legacy list).
            candidate = candidate.model_copy(update={"extracted": {**candidate.extracted, "kind": "payment"}})
        run.intents.append(intent)
        run.rights_context_warnings.clear()
        agent = self.registry.for_intent(intent)
        if agent is None:
            status, message, action = {
                Intent.GENERAL_HELP: (ExecutionStatus.SUCCESS, "help", NextAction.NONE),
                Intent.APP_TOUR: (ExecutionStatus.SUCCESS, "help", NextAction.NONE),
                Intent.CLARIFICATION_REQUIRED: (
                    ExecutionStatus.NEEDS_CLARIFICATION,
                    "clarify",
                    NextAction.PROVIDE_INFO,
                ),
            }.get(intent, (ExecutionStatus.UNSUPPORTED, "unsupported", NextAction.NONE))
            run.results.append(
                AgentResult(
                    agent=_ROOT,
                    intent=intent,
                    status=status,
                    user_message=tr(run.language, message),
                    next_action=action,
                )
            )
            return
        registration = agent.registration
        required = set(registration.required_permissions)
        if permission := INTENT_PERMISSIONS.get(intent):
            required.add(permission)
        if intent in {Intent.WAGE_ANALYSIS, Intent.OVERTIME_ANALYSIS}:
            required.add(Permission.PROFILE_READ)
        if not required <= WORKER_PERMISSIONS:
            run.fail(ErrorCode.FORBIDDEN)
            return
        if run.pending is not None and intent in MUTATIONS:
            run.results.append(
                AgentResult(
                    agent=registration.name,
                    intent=intent,
                    status=ExecutionStatus.NEEDS_CLARIFICATION,
                    user_message=tr(run.language, "next_change"),
                    next_action=NextAction.PROVIDE_INFO,
                )
            )
            return

        context: dict[str, Any] = {"explicit_action": explicit}
        prompt = "specialist.v1"
        if intent in {Intent.LANGUAGE_SELECTION, Intent.ONBOARDING, Intent.PROFILE_UPDATE}:
            prompt = "profile.v1"
            if run.profile is not None and intent != Intent.LANGUAGE_SELECTION:
                context["profile"] = run.profile.model_dump(
                    mode="json",
                    include={
                        "display_name",
                        "preferred_language",
                        "ui",
                        "employment",
                        "onboarding_completed",
                        "version",
                    },
                )
        elif intent == Intent.DAILY_WAGE_RECORD:
            prompt = "wage_parse.v1"
        elif intent in {Intent.WAGE_ANALYSIS, Intent.OVERTIME_ANALYSIS} and run.profile is not None:
            context["employment"] = run.profile.employment.model_dump(mode="json", include=_WAGE_CONTEXT_FIELDS)
        spent = int(run.ctx.snapshot().get("model_calls", 0))
        # Agents see only the budget that is actually left after routing, so they degrade to deterministic
        # parsing / a clarification question instead of tripping the hard per-request limit.
        model_limit = max(0, min(registration.max_model_calls, self.settings.max_model_calls_per_request - spent))
        diary = uses_diary(intent, candidate.extracted, text)
        if explicit or diary:
            model_limit = 0
        if diary:
            allowed_tools = [name for name in registration.tools if name in DIARY_TOOLS]
        elif intent in WAGE_READS:
            allowed_tools = registration.tools
        elif intent == Intent.GENERAL_HELP and HELP_NEARBY_TOOL in registration.tools:
            # One light model call may pick a knowledge entry for an unfamiliar wording; never free text.
            model_limit = 0 if candidate.extracted.get("kb_id") else min(model_limit, 1)
            allowed_tools = [HELP_NEARBY_TOOL]
        else:
            allowed_tools = [tool for tool in RIGHTS_TOOLS.get(intent, ()) if tool in registration.tools]
        rights = intent in RIGHTS_INTENTS
        if rights:
            if intent != Intent.LABOUR_RIGHTS:
                model_limit = 0
            if (intent == Intent.LABOUR_RIGHTS and text) or intent in {
                Intent.EMPLOYMENT_CONTRACT,
                Intent.SUPPORT_CENTRE_SEARCH,
                Intent.NAVIGATION,
            }:
                await self._personalize_rights(run, intent, context, include_ledger=bool(model_limit and self.llm))
            if intent == Intent.EMPLOYMENT_CONTRACT and contract_draft is not None:
                context["contract_fields"] = contract_draft["fields"]
                context["contract_followup"] = contract_followup
            if intent == Intent.LABOUR_RIGHTS:
                prompt = "rights_answer.v1"
        timeout_seconds = min(registration.timeout_seconds, run.ctx.remaining_seconds())
        if timeout_seconds <= 0:
            raise CoreFailure(ErrorCode.TIMEOUT)
        task = TaskEnvelope(
            request_id=run.ctx.request_id,
            session_id=run.session_id,
            user_id=run.principal.user_id,
            source=source,
            detected_language=detected,
            detected_script=detect_script(text),
            preferred_language=run.preference,
            response_script=run.language.script,
            primary_intent=intent,
            additional_intents=follow_up or [],
            selected_agent=registration.name,
            objective=registration.description,
            untrusted_input=text,
            extracted_slots=candidate.extracted,
            context=context,
            allowed_tools=allowed_tools,
            granted_permissions=sorted(required),
            requires_confirmation=intent in MUTATIONS and not (explicit and intent == Intent.LANGUAGE_SELECTION),
            confirmed_change_id=confirmed_change_id,
            budget=ExecutionBudget(
                max_model_calls=model_limit,
                max_tool_calls=self.settings.max_tool_calls_per_request,
                cost_limit_usd=self.settings.request_cost_limit_usd,
                timeout_seconds=timeout_seconds,
            ),
            expected_result_schema=registration.output_schema,
            prompt_version=prompt,
        )
        extras = {"execution_context": run.ctx} if rights or intent == Intent.GENERAL_HELP else {}
        if intent == Intent.GENERAL_HELP:
            extras["knowledge_profile"] = run.profile
            extras["knowledge_matches"] = run.knowledge_matches
        deps = AgentDeps(
            self.repo,
            (self.llm if rights else self._model(run)) if model_limit else None,
            ToolBudget(run.ctx, frozenset(allowed_tools)),
            extras,
        )
        try:
            async with asyncio.timeout(timeout_seconds):
                result = self._validated_result(await agent.run(task, deps), task)
            if result.proposed_changes:
                change = result.proposed_changes[0]
                if source == InputSource.VOICE_TRANSCRIPT and change.kind == StateChangeKind.WAGE_RECORD_CREATE:
                    if run.profile is None or not run.profile.onboarding_completed:
                        run.ctx.charge_tool("list_employment")
                        jobs = await list_employment(self.repo, run.principal)
                        if not any(job.user_id == run.principal.user_id for job in jobs):
                            run.results.append(_clarify(task, ["job"]))
                            return
                    if not allows(run.profile, Consent.WAGE_RECORDS):
                        raise CoreFailure(ErrorCode.CONSENT_REQUIRED)
                if task.requires_confirmation or change.requires_confirmation:
                    started = perf_counter()
                    if change.kind in {
                        StateChangeKind.DIARY_RECORD_CREATE,
                        StateChangeKind.REMINDER_SET,
                    } and not allows(run.profile, Consent.WAGE_RECORDS):
                        raise CoreFailure(ErrorCode.CONSENT_REQUIRED)
                    await self._save_confirmation(run, change, follow_up or [])
                    assert run.pending is not None
                    result.proposed_changes = [run.pending.change]
                    result.receipts.append(
                        ToolReceipt(
                            tool="save_confirmation", status="ok", duration_ms=(perf_counter() - started) * 1000
                        )
                    )
                else:
                    run.ctx.charge_tool(CHANGE_TOOLS[change.kind])
                    result = await self._apply(run, change)
            if rights:
                result.warnings.extend(run.rights_context_warnings)
                run.rights_context_warnings.clear()
            run.results.append(result)
        except Exception as exc:
            run.fail(_error_code(exc), model_turn=isinstance(exc, ModelError))

    @staticmethod
    def _validated_result(raw: AgentResult, task: TaskEnvelope) -> AgentResult:
        try:
            result = AgentResult.model_validate(raw.model_dump())
            if result.agent != task.selected_agent or result.intent != task.primary_intent:
                raise ValueError("Agent result does not match task")
            if len(result.proposed_changes) > 1:
                raise ValueError("Only one state change per step")
            for change in result.proposed_changes:
                allowed_change = MUTATIONS.get(task.primary_intent)
                if task.primary_intent == Intent.DAILY_WAGE_RECORD and uses_diary(
                    task.primary_intent, task.extracted_slots, task.untrusted_input
                ):
                    allowed_change = StateChangeKind.DIARY_RECORD_CREATE
                if change.kind != allowed_change or result.status not in _NO_ERROR:
                    raise ValueError("State change does not match task")
                if task.requires_confirmation:
                    change.requires_confirmation = True
                if change.kind == StateChangeKind.WAGE_RECORD_CREATE:
                    WageEntryDraft.model_validate(change.payload)
                elif change.kind == StateChangeKind.DIARY_RECORD_CREATE:
                    if DiaryProposal.model_validate(change.payload).intent != task.primary_intent:
                        raise ValueError("Diary intent does not match task")
                elif change.kind == StateChangeKind.REMINDER_SET:
                    ReminderSchedule.model_validate(change.payload)
                elif change.kind == StateChangeKind.PROFILE_UPDATE:
                    ProfilePatch.model_validate(change.payload)
                elif not {"preferred_language"} <= set(change.payload) <= {"preferred_language", "preferred_script"}:
                    raise ValueError("Invalid language change")
                else:
                    Language(change.payload["preferred_language"])
                    Script(change.payload.get("preferred_script", DEFAULT_SCRIPT))
            return result
        except (AttributeError, ValidationError, ValueError):
            raise CoreFailure(ErrorCode.INVALID_MODEL_OUTPUT) from None

    def _reuse_submission(self, run: RequestRun, existing: PendingConfirmation) -> None:
        if (
            existing.user_id != run.principal.user_id
            or existing.session_id != run.session_id
            or existing.submission_fingerprint != run.submission_fingerprint
        ):
            raise CoreFailure(ErrorCode.IDEMPOTENCY_CONFLICT)
        if not existing.resolved and self._expired(existing):
            raise CoreFailure(ErrorCode.CONFIRMATION_EXPIRED)
        run.pending = existing
        run.preference, run.script = existing.reply_language, existing.reply_script
        intent = CHANGE_INTENTS[existing.change.kind]
        if existing.change.kind == StateChangeKind.DIARY_RECORD_CREATE:
            intent = DiaryProposal.model_validate(existing.change.payload).intent
        run.intents.append(intent)
        run.results.append(
            AgentResult(
                status=ExecutionStatus.NEEDS_CONFIRMATION,
                agent=_ROOT,
                intent=intent,
                user_message=existing.change.summary_for_user,
                next_action=NextAction.CONFIRM,
            )
        )

    async def _save_confirmation(self, run: RequestRun, change: ProposedStateChange, follow_up: list[Intent]) -> None:
        submission = run.operation_confirmation_id if change.kind in SUBMISSION_KEYED else None
        if submission is not None:
            change = change.model_copy(update={"change_id": submission})
        pending = PendingConfirmation(
            confirmation_id=change.change_id,
            user_id=run.principal.user_id,
            session_id=run.session_id,
            request_id=run.ctx.request_id,
            change=change,
            follow_up_intents=follow_up,
            reply_language=run.preference,
            reply_script=run.language.script,
            expires_at=utcnow() + timedelta(seconds=self.settings.confirmation_ttl_seconds),
            submission_fingerprint=run.submission_fingerprint if submission is not None else None,
        )
        run.ctx.charge_tool("save_confirmation")
        try:
            await self.repo.save_confirmation(pending)
        except Exception as exc:
            if _error_code(exc) != ErrorCode.CONFLICT:
                raise
            run.ctx.charge_tool("get_confirmation")
            existing = await self.repo.get_confirmation(run.principal.user_id, pending.confirmation_id)
            if (
                existing is None
                or existing.user_id != pending.user_id
                or existing.session_id != pending.session_id
                or (submission is not None and existing.submission_fingerprint != run.submission_fingerprint)
                or (existing.request_id != pending.request_id and change.kind not in SUBMISSION_KEYED)
                or existing.change.kind != change.kind
                or (submission is None and existing.change.payload != change.payload)
            ):
                raise CoreFailure(ErrorCode.IDEMPOTENCY_CONFLICT) from None
            if existing.resolved and submission is None:
                # Legacy clients lack a submission ID. Allow a new proposal after a resolved one.
                fresh = sha256(f"{pending.confirmation_id}:{run.ctx.request_id}".encode()).hexdigest()
                pending = pending.model_copy(
                    update={
                        "confirmation_id": fresh,
                        "change": change.model_copy(update={"change_id": fresh}),
                    }
                )
                run.ctx.charge_tool("save_confirmation")
                await self.repo.save_confirmation(pending)
            elif not existing.resolved and self._expired(existing):
                raise CoreFailure(ErrorCode.CONFIRMATION_EXPIRED) from None
            else:
                pending = existing
        run.pending = pending

    @staticmethod
    def _expired(pending: PendingConfirmation) -> bool:
        return pending.expires_at.tzinfo is None or pending.expires_at <= utcnow()

    async def handle_confirm(
        self, principal: Principal, request: AgentConfirmRequest, ctx: ExecutionContext
    ) -> AgentMessageResponse:
        run = RequestRun(principal, request.session_id, ctx, DEFAULT_LANGUAGE)
        try:
            if ctx.principal.user_id != principal.user_id:
                raise CoreFailure(ErrorCode.FORBIDDEN)
            async with asyncio.timeout(ctx.remaining_seconds()):
                await self._confirm(run, request)
        except Exception as exc:
            run.fail(_error_code(exc))
        return await self._finish(run)

    async def _confirm(self, run: RequestRun, request: AgentConfirmRequest) -> None:
        await self._load_profile(run)
        run.ctx.charge_tool("get_confirmation")
        pending = await self.repo.get_confirmation(run.principal.user_id, request.confirmation_id)
        if (
            pending is None
            or pending.user_id != run.principal.user_id
            or pending.session_id != run.session_id
            or pending.confirmation_id != request.confirmation_id
        ):
            raise CoreFailure(ErrorCode.NOT_FOUND)
        if not (run.profile and run.profile.language_confirmed):
            # Answer in the language/script the worker used when the confirmation was requested.
            run.preference, run.script = pending.reply_language, pending.reply_script
        intent = CHANGE_INTENTS[pending.change.kind]
        if pending.change.kind == StateChangeKind.DIARY_RECORD_CREATE:
            intent = DiaryProposal.model_validate(pending.change.payload).intent
        run.intents.append(intent)
        if pending.resolved and (not request.approved or pending.change.kind not in RECOVERABLE):
            raise CoreFailure(ErrorCode.CONFLICT)
        if not pending.resolved and self._expired(pending):
            raise CoreFailure(ErrorCode.CONFIRMATION_EXPIRED)
        if request.approved and INTENT_PERMISSIONS[intent] not in WORKER_PERMISSIONS:
            raise CoreFailure(ErrorCode.FORBIDDEN)
        if request.approved and not pending.resolved and pending.change.kind == StateChangeKind.PROFILE_UPDATE:
            version = profile_revision(pending.change.change_id)
            current = run.profile.version if run.profile is not None else 0
            if version is not None and version != current:
                raise CoreFailure(ErrorCode.CONFLICT)

        run.ctx.charge_tool("resolve_confirmation")
        # Reserve the write budget before consuming the one-time approval.
        if request.approved:
            run.ctx.charge_tool(CHANGE_TOOLS[pending.change.kind])
        if not request.approved:
            if not await self.repo.resolve_confirmation(run.principal.user_id, pending.confirmation_id):
                raise CoreFailure(
                    ErrorCode.CONFIRMATION_EXPIRED
                    if not pending.resolved and self._expired(pending)
                    else ErrorCode.CONFLICT
                )
            run.results.append(
                AgentResult(
                    agent=_ROOT,
                    intent=intent,
                    status=ExecutionStatus.SUCCESS,
                    user_message=tr(run.language, "cancelled"),
                )
            )
            return

        with approval_scope(pending, run.ctx.request_id):
            if not await self.repo.resolve_confirmation(run.principal.user_id, pending.confirmation_id):
                raise CoreFailure(
                    ErrorCode.CONFIRMATION_EXPIRED
                    if not pending.resolved and self._expired(pending)
                    else ErrorCode.CONFLICT
                )
            result = await self._apply(run, pending.change)
        run.results.append(result)
        if result.status != ExecutionStatus.SUCCESS or pending.change.kind != StateChangeKind.WAGE_RECORD_CREATE:
            return
        work_date = pending.change.payload["work_date"]
        for follow_up in dict.fromkeys(pending.follow_up_intents[:MAX_STEPS]):
            if follow_up in WAGE_READS:
                await self._step(
                    run,
                    IntentCandidate(intent=follow_up, confidence=1, extracted={"start": work_date, "end": work_date}),
                    source=InputSource.SYSTEM_EVENT,
                    confirmed_change_id=pending.change.change_id,
                )

    async def _apply(self, run: RequestRun, change: ProposedStateChange) -> AgentResult:
        raw = await self.applier.apply(run.principal, change, request_id=run.ctx.request_id)
        result = AgentResult.model_validate(raw.model_dump())
        if change.kind == StateChangeKind.DIARY_RECORD_CREATE and result.status == ExecutionStatus.PARTIAL_SUCCESS:
            result.user_message = pick_phase3(DIARY_PARTIAL_SAVE, run.language)
            return result
        if result.status != ExecutionStatus.SUCCESS:
            result.user_message = error_message(run.language, result.error_code or ErrorCode.INTERNAL_ERROR)
            return result
        if change.kind == StateChangeKind.LANGUAGE_SET:
            run.preference = Language(change.payload["preferred_language"])
            if (script := change.payload.get("preferred_script")) is not None:
                run.script = Script(script)
        elif change.kind == StateChangeKind.PROFILE_UPDATE:
            if (selected := change.payload.get("preferred_language")) is not None:
                run.preference = Language(selected)
        if change.kind != StateChangeKind.WAGE_RECORD_CREATE:
            saved = result.data.get("profile")
            if isinstance(saved, dict) and saved.get("user_id", run.principal.user_id) == run.principal.user_id:
                if "ui" in saved:
                    run.ui = UIPreferences.model_validate(saved["ui"]).model_dump(mode="json")
            if change.kind == StateChangeKind.LANGUAGE_SET and not (isinstance(saved, dict) and "ui" in saved):
                run.ui = {
                    **(run.ui or UIPreferences().model_dump(mode="json")),
                    "language": run.preference.value,
                    "script": run.language.script.value,
                    "direction": text_direction(run.preference, run.language.script),
                }
        if change.kind in {StateChangeKind.DIARY_RECORD_CREATE, StateChangeKind.REMINDER_SET}:
            result.user_message = saved_copy(change.kind, run.language)
            return result
        result.user_message = tr(
            run.language,
            {
                StateChangeKind.LANGUAGE_SET: "language_saved",
                StateChangeKind.PROFILE_UPDATE: "profile_saved",
                StateChangeKind.WAGE_RECORD_CREATE: "wage_saved",
            }[change.kind],
        )
        return result

    async def _finish(self, run: RequestRun) -> AgentMessageResponse:
        if not run.results:
            run.fail(ErrorCode.INTERNAL_ERROR)
        statuses = {result.status for result in run.results}
        if run.pending is not None:
            status = ExecutionStatus.NEEDS_CONFIRMATION
        elif len(statuses) == 1:
            status = run.results[0].status
        elif statuses & _NO_ERROR:
            status = ExecutionStatus.PARTIAL_SUCCESS
        else:
            status = run.results[0].status
        snapshot = run.ctx.snapshot()
        execution = ExecutionSummary(
            request_id=run.ctx.request_id,
            trace_id=run.ctx.trace_id,
            intents=list(dict.fromkeys(run.intents)),
            agents=list(dict.fromkeys(result.agent for result in run.results)),
            model_calls=snapshot["model_calls"],
            tool_calls=snapshot["tool_calls"],
            duration_ms=(perf_counter() - run.started) * 1000,
            status=status,
        )
        if run.ctx.remaining_seconds() > 0:
            telemetry = ExecutionRecord(
                **execution.model_dump(exclude={"agents"}),
                agents=[name for name in execution.agents if name in SAFE_AGENT_NAMES],
                tokens=snapshot.get("tokens", {}),
                est_cost_usd=snapshot.get("est_cost_usd"),
                models_used=[name for name in snapshot.get("models_used", []) if name in SAFE_MODELS],
                tools_used=[name for name in snapshot.get("tools_used", []) if name in SAFE_TOOLS or name == "other"],
                tool_statuses={
                    receipt.tool: receipt.status
                    for result in run.results
                    for receipt in result.receipts
                    if receipt.tool in SAFE_TOOLS
                },
                errors=sorted({result.error_code for result in run.results if result.error_code is not None}),
            )
            try:
                async with asyncio.timeout(min(0.25, run.ctx.remaining_seconds())):
                    await self.repo.record_execution(run.principal.user_id, telemetry.model_dump(mode="json"))
            except Exception:  # noqa: S110 - telemetry failures can contain sensitive provider details
                # Observability must never discard an acknowledged write or pending confirmation.
                pass
        return AgentMessageResponse(
            status=status,
            message="\n".join(result.user_message for result in run.results),
            language=run.preference,
            script=run.language.script,
            results=run.results,
            pending_confirmation=run.pending,
            ui_preferences=run.ui,
            execution=execution,
        )


def build_core(settings: Settings, repo: Repository, llm: LLMClient | None, applier: StateChangeApplier) -> HaqMeraCore:
    return HaqMeraCore(settings, repo, llm, applier)
