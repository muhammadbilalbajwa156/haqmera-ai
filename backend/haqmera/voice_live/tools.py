from collections.abc import Awaitable, Callable
from datetime import date
from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Any, Literal
from uuid import uuid4

from google.genai import types
from pydantic import Field, StrictStr, ValidationError

from haqmera.api.services import Services
from haqmera.assistant.employment import list_employment
from haqmera.assistant.preferences import get_preferences
from haqmera.core.interfaces import Principal
from haqmera.core.localization import Locale, for_speech
from haqmera.legal.library.config import library_settings
from haqmera.rights_copy import rights_text
from haqmera.runtime.context import RequestExecutionContext, within_deadline
from haqmera.runtime.errors import ConsentRequired, Forbidden, InvalidRequest, RuntimeFailure
from haqmera.schemas.common import (
    ErrorCode,
    ExecutionStatus,
    InputSource,
    Intent,
    Language,
    Script,
    StrictModel,
    pakistan_today,
)
from haqmera.schemas.envelope import AgentMessageRequest, AgentMessageResponse, StateChangeKind
from haqmera.schemas.rights import ClaimKind, RightsAnswer, VerificationStatus
from haqmera.security.consent import Consent, allows
from haqmera.storage.records import is_expired
from haqmera.tools.number_parser import normalize_text
from haqmera.voice.confirm import financial_readback
from haqmera.voice.indic_script import to_urdu_script
from haqmera.voice.spoken import without_source_excerpt
from haqmera.voice.transcript_script import has_indic_script
from haqmera.voice.wage_slots import voice_payment_slots
from haqmera.voice_live.briefing import briefing_facts, wage_inputs
from haqmera.voice_live.config import VoiceLiveSettings
from haqmera.voice_live.grounded import with_say
from haqmera.voice_live.tools_library import TOOL_DESCRIPTION, TOOL_NAME, LibraryToolArgs, search_legal_library
from haqmera.voice_live.tools_places import HELP_NEARBY_TOOL, SPEC, find_help_nearby
from haqmera.voice_live.usage import Usage

Identifier = Annotated[StrictStr, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._~-]+$")]
ISODate = Annotated[StrictStr, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]
Amount = Annotated[StrictStr, Field(max_length=16, pattern=r"^[0-9]+(?:\.[0-9]{1,2})?$")]
Emit = Callable[[dict], Awaitable[None]]


class Empty(StrictModel):
    pass


class WageSummaryArgs(StrictModel):
    start: ISODate | None = None
    end: ISODate | None = None
    employment_id: Identifier | None = None


class CaseArgs(StrictModel):
    case_id: Identifier | None = None


class WageArgs(StrictModel):
    amount_pkr: Annotated[StrictStr, Field(min_length=1, max_length=100)]
    work_date: ISODate | Literal["today", "yesterday"]
    payment_date: ISODate | Literal["today", "yesterday"] | None = None
    hours_worked: Amount | None = None
    job: Annotated[StrictStr, Field(min_length=1, max_length=100)] | None = None


class AppQuestionArgs(StrictModel):
    question: StrictStr = Field(min_length=2, max_length=400)


class RightsArgs(StrictModel):
    question: StrictStr = Field(min_length=3, max_length=600)


_UNPRICED_CALL_USD = Decimal("0.004")  # far above the cost of one small shortlist call
_SPECS = {
    HELP_NEARBY_TOOL: SPEC,
    "get_briefing": (Empty, "Read confirmed primary-job briefing facts when the worker asks for a briefing."),
    "get_wage_summary": (WageSummaryArgs, "Get a contractual wage summary for one job. Defaults to this month."),
    "get_case_status": (
        CaseArgs,
        "Read statuses of the worker's cases. Include a case ID only if the worker knows it.",
    ),
    "prepare_wage_record": (
        WageArgs,
        "Prepare a received-PKR payment for in-app approval. Requires amount and work date from the worker. "
        "Pass the amount exactly as spoken, including local number words. Do not round or choose between amounts. "
        "Use today or yesterday literally for clear relative dates, otherwise use YYYY-MM-DD. "
        "Pass payment_date for the date the worker received the money and work_date for the date they worked. "
        "Ask about unclear dates. Omit payment_date only when the worker says the dates are the same. "
        "If there are several jobs, ask for the exact job name or occupation. This tool does not save a wage.",
    ),
    "ask_rights": (
        RightsArgs,
        "Find verified labour-rights information for the worker's question. Omit names and contact details.",
    ),
    "start_complaint_review": (Empty, "Use when the worker asks to prepare or review a complaint in the app."),
    "answer_app_question": (
        AppQuestionArgs,
        "Answer any question about the HaqMera app (how to use a screen or button, login, voice, privacy, settings) "
        "or about the worker's own saved details (name, city, job, agreed wage, hours, pay day, employer). "
        "Also use for today's recorded pay, this month's pay received, outstanding pay or workdays, "
        "and the last payment amount and date. "
        "Use for making or downloading a report too. Call afresh each turn with the worker's latest words "
        "verbatim. The response echoes `question`. Speak `say` only when it answers the current question.",
    ),
    TOOL_NAME: (LibraryToolArgs, TOOL_DESCRIPTION),
}


def declarations() -> list[types.FunctionDeclaration]:
    return [
        types.FunctionDeclaration(name=name, description=description, parameters_json_schema=schema.model_json_schema())
        for name, (schema, description) in _SPECS.items()
        if name != TOOL_NAME or library_settings().enabled
    ]


def _failure(code: str) -> dict:
    return {"status": "error", "code": code}


_RESPELLED_FIT = 0.8


class LiveTools:
    def __init__(
        self,
        services: Services,
        settings: VoiceLiveSettings,
        principal: Principal,
        session_id: str,
        language: Language,
        usage: Usage,
        emit: Emit,
        *,
        operation_scope: str,
    ) -> None:
        self.services = services
        self.settings = settings
        self.principal = principal
        self.session_id = session_id
        self.language = language
        self.usage = usage
        self.emit = emit
        self.operation_scope = operation_scope
        # Set by the bridge: awaits Cloud Speech-to-Text's Urdu-script caption of the worker's latest turn.
        self.caption: Callable[[], Awaitable[str | None]] | None = None

    async def call(self, name: str, raw: dict, call_id: str) -> dict:
        # Consequential results carry backend-authored speech built only from the verified facts (O01).
        result = await self._call(name, raw, call_id)
        return result if name == "answer_app_question" else with_say(name, result, self.language)

    async def _call(self, name: str, raw: dict, call_id: str) -> dict:
        if name not in _SPECS or (name == TOOL_NAME and not library_settings().enabled):
            return _failure("TOOL_NOT_ALLOWED")
        try:
            args = _SPECS[name][0].model_validate(raw)
            ctx = RequestExecutionContext(uuid4().hex, self.principal, self.services.settings)
            remaining = max(Decimal(0), Decimal(str(self.settings.max_estimated_usd)) - self.usage.known_cost)
            ctx.budget.cost_limit_usd = min(ctx.budget.cost_limit_usd, float(remaining))
            check_active = getattr(self.services.repo, "check_active", None)
            if check_active is not None:

                async def account_active() -> None:
                    await check_active(self.principal.user_id)

                await within_deadline(ctx, account_active)
                ctx.before_model_dispatch = account_active
            try:
                return await within_deadline(ctx, lambda: self._run(name, args, call_id, ctx))
            finally:
                ctx.finish_model_span()
                activity = ctx.snapshot()
                self.usage.tool_model_calls += activity["model_calls"]
                if (cost := activity["est_cost_usd"]) is None:
                    # A model call cut off by its deadline reports no usage. Count it at a deliberately high price
                    # so the session's cost cap still holds, instead of ending the conversation.
                    self.usage.estimated_tool_cost += _UNPRICED_CALL_USD * max(1, activity["model_calls"])
                else:
                    self.usage.estimated_tool_cost += Decimal(str(cost))
        except (ValidationError, ValueError):
            return _failure(ErrorCode.VALIDATION_ERROR.value)
        except RuntimeFailure as exc:
            return _failure(exc.error_code.value)
        except Exception:
            return _failure(ErrorCode.INTERNAL_ERROR.value)

    async def _app_question(self, question: str, ctx: RequestExecutionContext) -> dict:
        """Product and own-profile answers from the reviewed knowledge base, the same one the text assistant uses."""
        from haqmera.assistant.knowledge import knowledge_base, legal, matching_entry, unknown_reply
        from haqmera.assistant.knowledge.personal_answers import read_answer

        repo = self.services.repo
        key = self.language.value
        kb = knowledge_base()
        if self.language != Language.ENGLISH and has_indic_script(question):
            # Gemini often hears Urdu as Hindi (Devanagari) and Punjabi as Gurmukhi; the bank is in Urdu script.
            # Use the worker's own words from this turn's caption, else a letter-by-letter rewrite.
            caption = await self.caption() if self.caption is not None else None
            question = caption or to_urdu_script(question)
        entry = matching_entry(kb, question)
        if legal(question) and (entry is None or not entry.fast):
            return with_say("ask_rights", await self._rights(question, ctx), self.language)
        # The model sometimes passes a bare topic ("daily wage", "میری دیہاڑی"); retry it as a plain question.
        for asked in (f"what is my {question}", f"{question} کیا ہے؟"):
            if entry is not None:
                break
            entry = matching_entry(kb, asked)
        if entry is None and (respelled := kb.respell(question)) != question:
            # Speech recognition sometimes adds or swaps one letter ("ورپورٹ" for "رپورٹ"); accept only a close fit.
            close = kb.best(respelled, _RESPELLED_FIT)
            if close is not None and not legal(respelled):
                entry = matching_entry(kb, respelled, close.entry.id)
        heard = " ".join(getattr(self, "heard", "").split())
        if entry is None and heard and heard != question.strip():
            # The model sometimes rewords or translates the question; try the worker's own words from this turn.
            match = kb.fast_match(heard)
            if match is not None and match.score == 1.0 and not legal(heard):
                entry = matching_entry(kb, heard, match.entry.id)
        if entry is None:
            # Meaning search over the reviewed bank, then the small model among the closest entries.
            from haqmera.assistant.knowledge.semantic import smart_pick
            from haqmera.models.budget import BudgetedModel

            llm = getattr(self.services.orchestrator, "llm", None)
            picked = await smart_pick(
                BudgetedModel(llm, ctx) if llm is not None else None,
                kb,
                question,
                settings=self.services.settings,
                ctx=ctx,
            )
            if picked is not None:
                entry = matching_entry(kb, question, picked)
        if entry is None:
            return {"status": "not_found", "say": unknown_reply(key)}
        profile = None
        if entry.field is not None:
            ctx.charge_tool("get_profile")
            profile = await repo.get_profile(self.principal.user_id)
        found = await read_answer(repo, ctx, entry, key, profile=profile)
        return {"status": "success", "say": for_speech(found.text)}

    async def _run(self, name: str, args: Any, call_id: str, ctx: RequestExecutionContext) -> dict:
        repo = self.services.repo
        principal = self.principal
        today = pakistan_today()
        if name in {"get_briefing", "get_wage_summary"}:
            profile = await repo.get_profile(principal.user_id)
            if profile is not None and profile.user_id != principal.user_id:
                raise Forbidden()
            if not allows(profile, Consent.WAGE_RECORDS):
                raise ConsentRequired()
        if name == "get_briefing":
            return {"status": "success", "facts": await briefing_facts(repo, principal, today)}
        if name == "get_wage_summary":
            start = date.fromisoformat(args.start) if args.start else today.replace(day=1)
            end = date.fromisoformat(args.end) if args.end else today
            if not start <= end <= today or (end - start).days > 366:
                raise InvalidRequest()
            inputs = await wage_inputs(repo, principal, start, end, today, args.employment_id)
            ledger = inputs.ledger(start, end, today)
            fields = {
                "status",
                "period_start",
                "period_end",
                "received_pkr",
                "expected_pkr",
                "outstanding_pkr",
                "basis",
            }
            if not ledger.record_ids:
                return {"status": "no_records"}
            if "possible_duplicate" in ledger.missing_inputs:
                # Give the recorded totals with the flag so the worker hears the figures and is asked to check
                # the diary for repeated entries, instead of a bare refusal.
                return {
                    "status": "needs_review",
                    "code": "POSSIBLE_DUPLICATE_RECEIPTS",
                    "summary": ledger.model_dump(mode="json", include={"period_start", "period_end", "received_pkr"}),
                    "note": "Some receipts look repeated. Say the recorded total may include duplicates and ask the "
                    "worker to check the diary in the app.",
                }
            return {"status": "success", "summary": ledger.model_dump(mode="json", include=fields)}
        if name == "answer_app_question":
            result = await self._app_question(args.question, ctx)
            return {**result, "question": args.question}
        if name == "get_case_status":
            result = await self._message(
                ctx, action=Intent.COMPLAINT_TRACKING, action_payload={"case_id": args.case_id} if args.case_id else {}
            )
            if result.status != ExecutionStatus.SUCCESS:
                return self._status(result)
            data = next((item.data for item in result.results if item.intent == Intent.COMPLAINT_TRACKING), {})
            case_fields = {"internal_status", "external_status", "external_status_source"}
            return {
                "status": "success",
                "cases": [{k: v for k, v in row.items() if k in case_fields} for row in data.get("cases", [])[:5]],
                "complaints": [{"status": row["status"]} for row in data.get("complaints", [])[:5]],
                "more_available": max(len(data.get("cases", [])), len(data.get("complaints", []))) > 5,
            }
        if name == TOOL_NAME:
            return await search_legal_library(
                args,
                language=self.language,
                ctx=ctx,
                usage=self.usage,
                max_estimated_usd=Decimal(str(self.settings.max_estimated_usd)),
                max_rights_calls=self.settings.max_rights_calls,
                emit=self.emit,
            )
        if name == "prepare_wage_record":
            return await self._prepare(args, call_id, ctx)
        if name == HELP_NEARBY_TOOL:
            ctx.charge_tool(HELP_NEARBY_TOOL)
            prefs = await get_preferences(repo, principal.user_id)
            return await find_help_nearby(repo, principal, Locale(self.language, prefs.script), args, self.emit)
        if name == "ask_rights":
            return await self._rights(args.question, ctx)
        result = await self._message(ctx, action=Intent.COMPLAINT_PREPARATION)
        return (
            {**self._status(result), "guidance": result.message}
            if result.status == ExecutionStatus.SUCCESS
            else self._status(result)
        )

    async def _message(self, ctx: RequestExecutionContext, **kwargs: Any) -> AgentMessageResponse:
        return await self.services.orchestrator.handle_message(self.principal, self._request(**kwargs), ctx)

    def _request(self, **kwargs: Any) -> AgentMessageRequest:
        return AgentMessageRequest(
            session_id=self.session_id,
            source=InputSource.VOICE_TRANSCRIPT,
            client_language=self.language,
            client_script=Script.NATIVE,
            **kwargs,
        )

    @staticmethod
    def _status(answer: AgentMessageResponse) -> dict:
        code = next((item.error_code for item in answer.results if item.error_code), None)
        return {"status": answer.status.value, **({"code": code.value} if code else {})}

    async def _prepare(self, args: WageArgs, call_id: str, ctx: RequestExecutionContext) -> dict:
        record = {
            "kind": "payment",
            "payment_type": "wage",
            "work_date": args.work_date,
            "payment_date": args.payment_date or args.work_date,
            "amount_pkr": args.amount_pkr,
        }
        if args.hours_worked is not None:
            record["hours_worked"] = args.hours_worked
        if args.job:
            ctx.charge_tool("list_employment")
            jobs = await list_employment(self.services.repo, self.principal)
            job_name = normalize_text(args.job)
            matches = [
                job
                for job in jobs
                if job.user_id == self.principal.user_id
                and (
                    args.job == job.employment_id
                    or any(value and normalize_text(value) == job_name for value in (job.employer_name, job.occupation))
                )
            ]
            # Pass an invalid selection through diary validation for the same localized job guidance.
            record["employment_id"] = matches[0].employment_id if len(matches) == 1 else ""
        record = voice_payment_slots(record)
        result = await self._message(
            ctx,
            action=Intent.DAILY_WAGE_RECORD,
            action_payload={"record": record},
            client_operation_id=sha256(f"{self.operation_scope}:{call_id}".encode()).hexdigest(),
        )
        pending = result.pending_confirmation
        if result.status != ExecutionStatus.NEEDS_CONFIRMATION or pending is None:
            if result.status == ExecutionStatus.SUCCESS:
                return _failure("PROPOSAL_UNAVAILABLE")
            guidance = {
                **self._status(result),
                "guidance": result.message,
                "missing_information": list(
                    dict.fromkeys(field for item in result.results for field in item.missing_information)
                ),
            }
            await self.emit({"type": "guidance", "text": result.message})
            return guidance
        if (
            (pending.user_id, pending.session_id) != (self.principal.user_id, self.session_id)
            or pending.change.kind != StateChangeKind.DIARY_RECORD_CREATE
            or not pending.change.requires_confirmation
            or pending.resolved
            or is_expired(pending.expires_at)
        ):
            raise Forbidden()
        readback = financial_readback(pending)
        if len(readback) != 1:
            raise Forbidden()
        await self.emit(
            {
                "type": "confirmation",
                "session_id": pending.session_id,
                "confirmation_id": pending.confirmation_id,
                "expires_at": pending.expires_at.isoformat(),
                "summary": pending.change.summary_for_user,
                "financial_readback": readback,
            }
        )
        return {
            "status": "needs_confirmation",
            **readback[0],
            "hours_worked": record.get("hours_worked"),
            "confirmation": "Review and confirm in the app.",
        }

    async def _rights(self, question: str, ctx: RequestExecutionContext) -> dict:
        if self.usage.rights_calls >= self.settings.max_rights_calls:
            return _failure(ErrorCode.BUDGET_EXCEEDED.value)
        self.usage.rights_calls += 1
        handler = getattr(self.services.orchestrator, "handle_rights_question", None)
        if handler is None:
            return _failure(ErrorCode.FEATURE_NOT_IMPLEMENTED.value)
        answer = await handler(self.principal, self._request(text=question), ctx)
        if answer.status != ExecutionStatus.SUCCESS:
            return self._status(answer)
        result = next(
            (item for item in answer.results if item.intent == Intent.LABOUR_RIGHTS and "answer" in item.data), None
        )
        if result is None:
            return {"status": "no_verified_answer", "guidance": "Open the assistant for further guidance."}
        rights = RightsAnswer.model_validate(result.data["answer"])
        statements = []
        locale = Locale(answer.language, answer.script)
        for claim in rights.claims:
            if claim.kind != ClaimKind.VERIFIED_PROVISION:
                continue
            sources = [
                {"title": citation.title, "section": citation.section_ref, "url": str(citation.official_url)}
                for citation in claim.citations
                if citation.verification_status == VerificationStatus.VERIFIED and citation.official_url
            ]
            if sources:
                statements.append({"text": claim.text, "sources": sources[:2]})
        if not statements:
            return {"status": "no_verified_answer", "guidance": "Open the rights assistant for next steps."}
        response = {"status": "success", "verified_statements": statements[:3], "disclaimer": rights.disclaimer}
        await self.emit({"type": "rights", **response})
        # Original legal wording belongs with its citation on screen. Give the model only the spoken summaries.
        spoken = [
            {**statement, "text": text}
            for statement in statements[:3]
            if (text := without_source_excerpt(statement["text"], locale))
        ]
        return {
            **response,
            "verified_statements": spoken,
            **({"guidance": rights_text(locale, "source_open")} if not spoken else {}),
        }
