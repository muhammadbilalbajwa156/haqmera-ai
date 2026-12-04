"""Conversational onboarding: one short question at a time, resumable, correctable, confirm-before-save.

Answers live in an unconfirmed draft (users/{uid}/onboarding/current). Nothing reaches the worker's profile,
employment record or preferences until the worker approves the final review. Parsing is deterministic first;
Gemini (lightweight tier, structured output) is called at most once per answer, only for free text the parsers
could not read, and its output is re-parsed by the same deterministic parsers — it can never write directly.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from pydantic import Field, PrivateAttr, ValidationError

from haqmera.assistant import copy, store
from haqmera.assistant.localisation import localisation
from haqmera.assistant.parsing import (
    DISTRICTS,
    EMPLOYMENT_TYPES,
    OCCUPATIONS,
    PAY_SCHEDULES,
    PROVINCES,
    find_known_district,
    job_given_as_name,
    name_given_as_job,
    parse_choice,
    parse_district,
    parse_employer,
    parse_hours,
    parse_language_answer,
    parse_name,
    parse_occupation,
    parse_province,
    parse_start_date,
    parse_wage,
    parse_weekdays,
)
from haqmera.assistant.preferences import effective_preferences, get_preferences, recommend_features
from haqmera.automation.integrations import diary_store
from haqmera.automation.reminders import ensure_default_reminders
from haqmera.core.interfaces import LLMClient, Principal, Repository
from haqmera.core.localization import Locale, for_speech, money, month_label
from haqmera.models.errors import ModelError
from haqmera.prompts.registry import get_prompt
from haqmera.runtime.errors import (
    BudgetExceeded,
    Conflict,
    ConsentRequired,
    DeadlineExceeded,
    InvalidRequest,
    NotFound,
    Unavailable,
)
from haqmera.runtime.writes import set_consents
from haqmera.schemas.assistant import (
    OPTIONAL_STEPS,
    ChoiceOption,
    EmploymentDetails,
    EmploymentProfile,
    InputKind,
    OnboardingConfirmRequest,
    OnboardingRespondRequest,
    OnboardingStartRequest,
    OnboardingStatus,
    OnboardingStep,
    Preferences,
)
from haqmera.schemas.assistant import OnboardingState as BaseOnboardingState
from haqmera.schemas.assistant import OnboardingTurn as BaseOnboardingTurn
from haqmera.schemas.common import Language, Script, StrictModel, utcnow
from haqmera.schemas.domain import EmploymentInfo, PayBasis, ProfilePatch, WorkerProfile
from haqmera.schemas.registry import ModelTier
from haqmera.security.consent import Consent
from haqmera.storage.diary import DiaryRepository, _Transaction
from haqmera.tools.number_parser import grounded_span

STEPS: list[OnboardingStep] = [s for s in OnboardingStep if s != OnboardingStep.REVIEW]
QUESTION_STEPS = [s for s in STEPS if s != OnboardingStep.LANGUAGE]
MAX_MODEL_CALLS_PER_ONBOARDING = 8
DOC = "current"
REQUIRED_CONSENTS = (Consent.PROFILE_DETAILS, Consent.EMPLOYMENT_DETAILS)

_KIND = {
    OnboardingStep.LANGUAGE: (InputKind.CHOICE, "language"),
    OnboardingStep.NAME: (InputKind.TEXT, None),
    OnboardingStep.OCCUPATION: (InputKind.TEXT, "occupation"),
    OnboardingStep.PROVINCE: (InputKind.CHOICE, "province"),
    OnboardingStep.DISTRICT: (InputKind.TEXT, None),
    OnboardingStep.EMPLOYMENT_TYPE: (InputKind.CHOICE, "employment_type"),
    OnboardingStep.START_DATE: (InputKind.DATE, None),
    OnboardingStep.WAGE: (InputKind.MONEY, "wage_period"),
    OnboardingStep.HOURS: (InputKind.NUMBER, None),
    OnboardingStep.PAYMENT_SCHEDULE: (InputKind.CHOICE, "payment_schedule"),
    OnboardingStep.WEEKLY_HOLIDAYS: (InputKind.MULTI_CHOICE, "weekday"),
    OnboardingStep.EMPLOYER: (InputKind.TEXT, None),
    OnboardingStep.REVIEW: (InputKind.CONFIRM, None),
}


class OnboardingExtraction(StrictModel):
    """What the model may return: verbatim snippets only. Each is re-parsed deterministically."""

    name: str | None = Field(default=None, max_length=60)
    occupation: str | None = Field(default=None, max_length=80)
    province: str | None = Field(default=None, max_length=40)
    district: str | None = Field(default=None, max_length=60, description="city or district where they work")
    employment_type: str | None = Field(default=None, max_length=40)
    start_date: str | None = Field(default=None, max_length=40)
    wage_amount: str | None = Field(default=None, max_length=40)
    wage_period: str | None = Field(default=None, max_length=20)
    hours_per_day: str | None = Field(default=None, max_length=20)
    payment_schedule: str | None = Field(default=None, max_length=30)
    weekly_holidays: list[str] = Field(default_factory=list, max_length=7)
    employer_name: str | None = Field(default=None, max_length=120)
    corrections: list[OnboardingStep] = Field(default_factory=list, max_length=12)


class OnboardingState(BaseOnboardingState):
    voice_model_calls: int = Field(default=0, ge=0)


class OnboardingTurn(BaseOnboardingTurn):
    """One question (or the final review) for the frontend to show and speak."""

    heard: str | None = Field(default=None, max_length=300)
    review_decision: Literal["approve", "change"] | None = None


@dataclass(frozen=True)
class VoiceAnswer:
    heard: str
    occupation: str | None = None
    district: str | None = None
    wage: str | None = None


class VersionedOnboardingTurn(OnboardingTurn):
    _revision: int = PrivateAttr()

    @property
    def etag(self) -> str:
        return f'"{self._revision}"'


def _today() -> date:
    from zoneinfo import ZoneInfo

    from haqmera.schemas.assistant import PAKISTAN_TZ

    return utcnow().astimezone(ZoneInfo(PAKISTAN_TZ)).date()


class OnboardingService:
    def __init__(self, repo: Repository, llm: LLMClient | None) -> None:
        self.repo = repo
        self.llm = llm

    # ------------------------------------------------------------------ state

    async def _state(self, user_id: str) -> OnboardingState:
        state = await store.load(self.repo, user_id, "onboarding", DOC, OnboardingState)
        return state or OnboardingState(user_id=user_id)

    async def _save(self, state: OnboardingState) -> None:
        async def save(tx: _Transaction) -> None:
            await self.check_revision(tx, state)
            tx.write("onboarding", DOC, state.model_copy(update={"version": state.version + 1}))

        state.updated_at = utcnow()
        await DiaryRepository(getattr(self.repo, "diary_backend", self.repo))._atomic(state.user_id, save)
        state.version += 1

    @staticmethod
    async def check_revision(tx: _Transaction, state: OnboardingState) -> None:
        stored = await tx.read("onboarding", DOC)
        if (stored or {}).get("version", 0) != state.version:
            raise Conflict()

    def _locale(self, state: OnboardingState, fallback: Locale) -> Locale:
        lang = state.answers.get(OnboardingStep.LANGUAGE)
        return Locale(Language(lang), fallback.script) if lang else fallback

    @staticmethod
    def _next(state: OnboardingState) -> OnboardingStep:
        for step in STEPS:
            if step not in state.answers and step not in state.skipped:
                return step
        return OnboardingStep.REVIEW

    # ------------------------------------------------------------------ public API

    async def status(self, principal: Principal) -> VersionedOnboardingTurn:
        state = await self._state(principal.user_id)
        prefs = await get_preferences(self.repo, principal.user_id)
        return self._turn(state, Locale(prefs.language, prefs.script))

    async def start(self, principal: Principal, req: OnboardingStartRequest) -> VersionedOnboardingTurn:
        state = await self._state(principal.user_id)
        prefs = await get_preferences(self.repo, principal.user_id)
        if req.restart or state.status == OnboardingStatus.NOT_STARTED:
            if state.status == OnboardingStatus.COMPLETED and not req.restart:
                return self._turn(state, Locale(prefs.language, prefs.script))
            state = OnboardingState(
                user_id=principal.user_id,
                status=OnboardingStatus.IN_PROGRESS,
                started_at=utcnow(),
                version=state.version,
            )
            language = req.language or (prefs.language if prefs.language_confirmed else None)
            if language is not None:
                state.answers[OnboardingStep.LANGUAGE] = Language(language).value
            state.current_step = self._next(state)
            await self._save(state)
        return self._turn(state, Locale(prefs.language, prefs.script))

    async def respond(
        self,
        principal: Principal,
        req: OnboardingRespondRequest,
        ctx: Any = None,
        *,
        if_match: str | None = None,
        voice: VoiceAnswer | None = None,
    ) -> VersionedOnboardingTurn:
        state = await self._state(principal.user_id)
        self._check_etag(state, if_match)
        prefs = await get_preferences(self.repo, principal.user_id)
        if state.status == OnboardingStatus.COMPLETED:
            raise Conflict()
        if state.status == OnboardingStatus.NOT_STARTED and voice is None:
            state.status, state.started_at = OnboardingStatus.IN_PROGRESS, utcnow()
        step = req.step or state.current_step
        if step == OnboardingStep.REVIEW:
            raise InvalidRequest()  # the review is answered through /onboarding/confirm
        error: str | None = None
        understood: dict[str, Any] = {}
        model_calls = 0
        if req.skip:
            if step not in OPTIONAL_STEPS:
                error = "voice_cannot_skip" if voice else "cannot_skip"
            else:
                state.answers.pop(step, None)
                state.skipped = [*dict.fromkeys([*state.skipped, step])]
        else:
            value, error = self._parse(step, req.value, req.text, state)
            text = voice.heard if voice else req.text
            if voice and error is None and step in {OnboardingStep.NAME, OnboardingStep.EMPLOYER}:
                if not grounded_span(value, voice.heard):
                    error = "not_understood"
            if error is None:
                understood.update(self._apply(state, step, value))
            elif text and (voice or error in {"not_understood", "wage_period"}) and self._model_allowed(state):
                # Reserve the per-draft attempt durably before calling Gemini. Competing
                # requests reading the same draft version cannot both spend the slot.
                state.model_calls += 1
                await self._save(state)
                extracted, model_calls = await self._extract(text, step, state, ctx, current_only=voice is not None)
                state.model_calls -= 1 - model_calls
                understood.update(extracted)
                if voice is None or step.value in extracted:
                    error = None if step in state.answers else error
                if voice is None and error is not None:
                    understood.update(self._also(state, step, text))
            if error is None:
                understood.update(self._also(state, step, text, voice=voice))
        if error is not None and voice is None:
            state.attempts[step] = state.attempts.get(step, 0) + 1
        if error is None or (voice is None and state.current_step not in state.answers):
            state.current_step = self._next(state)
        if error is None or voice is None:
            if state.status == OnboardingStatus.NOT_STARTED:
                state.started_at = utcnow()
            state.status = (
                OnboardingStatus.AWAITING_CONFIRMATION
                if state.current_step == OnboardingStep.REVIEW
                else OnboardingStatus.IN_PROGRESS
            )
        await self._save(state)
        locale = self._locale(state, Locale(prefs.language, prefs.script))
        acknowledgement = None
        if error is None and (req.skip or step.value in understood):
            acknowledgement = (
                copy.pick(copy.VOICE_ACKNOWLEDGEMENTS, "skipped", locale)
                if voice and req.skip
                else self._acknowledge(state, step, locale, understood)
            )
        turn = self._turn(
            state,
            locale,
            error=error,
            understood=understood,
            acknowledgement=acknowledgement,
            voice=voice is not None,
            step=step if voice and error else None,
        )
        return turn.model_copy(update={"model_calls": model_calls})

    async def confirm(
        self, principal: Principal, req: OnboardingConfirmRequest, *, if_match: str | None = None
    ) -> VersionedOnboardingTurn:
        user_id = principal.user_id
        state = await self._state(user_id)
        self._check_etag(state, if_match)
        prefs = await get_preferences(self.repo, user_id)
        locale = self._locale(state, Locale(prefs.language, prefs.script))
        if state.status == OnboardingStatus.COMPLETED:
            return self._completed_turn(state, locale) if req.approved else self._turn(state, locale)
        if state.status != OnboardingStatus.AWAITING_CONFIRMATION:
            raise InvalidRequest()
        if not req.approved:
            state.status = OnboardingStatus.IN_PROGRESS
            state.current_step = OnboardingStep.NAME
            await self._save(state)
            return self._turn(state, locale)
        consents = {Consent(k): v for k, v in req.consents.items() if k in {c.value for c in Consent}}
        profile = await self.repo.get_profile(user_id)
        stored = profile.consents if profile else {}
        # What the worker chose on THIS review screen wins over earlier grants (a withdrawal must stop the save).
        effective = {c: consents.get(c, stored.get(c) is True) for c in REQUIRED_CONSENTS}
        if not all(effective.values()):
            if consents:
                await set_consents(self.repo, user_id, consents)
                await store.record_consents(
                    self.repo, user_id, {k.value: v for k, v in consents.items()}, "onboarding_review"
                )
            raise ConsentRequired()
        completed_at = utcnow()
        completed = state.model_copy(
            update={"status": OnboardingStatus.COMPLETED, "completed_at": completed_at, "updated_at": completed_at}
        )
        await self._persist(user_id, completed, locale, consents)
        state = completed
        state.version += 1
        try:
            await store.record_consents(
                self.repo, user_id, {k.value: v for k, v in consents.items()}, "onboarding_review"
            )
            await store.record_activity(self.repo, user_id, "onboarding_completed")
        except (Unavailable, NotFound):
            pass
        if consents.get(Consent.WAGE_RECORDS, stored.get(Consent.WAGE_RECORDS) is True):
            try:
                if (diary := diary_store(self.repo)) is not None:
                    await ensure_default_reminders(diary, user_id, completed_at)
            except Unavailable:
                # Onboarding is already complete. The greeting can retry reminder setup.
                pass
        return self._completed_turn(state, locale)

    @staticmethod
    def _check_etag(state: OnboardingState, if_match: str | None) -> None:
        if if_match is None:
            return
        value = if_match.removeprefix('"').removesuffix('"')
        if not value.isascii() or not value.isdecimal() or if_match != f'"{value}"':
            raise InvalidRequest()
        if if_match != f'"{state.version}"':
            raise Conflict()

    # ------------------------------------------------------------------ parsing

    def _parse(
        self, step: OnboardingStep, value: Any, text: str | None, state: OnboardingState
    ) -> tuple[Any, str | None]:
        raw = text if text is not None else ("" if value is None else str(value))
        etype = state.answers.get(OnboardingStep.EMPLOYMENT_TYPE)
        match step:
            case OnboardingStep.LANGUAGE:
                return parse_language_answer(value, text)
            case OnboardingStep.NAME:
                # "میں راج مستری آں" answers the job question, not the name question.
                return (None, "not_understood") if job_given_as_name(raw, raw) else parse_name(raw)
            case OnboardingStep.OCCUPATION:
                if value in OCCUPATIONS:
                    return value, None
                return (None, "not_understood") if name_given_as_job(raw, raw) else parse_occupation(raw)
            case OnboardingStep.PROVINCE:
                return parse_province(raw)
            case OnboardingStep.DISTRICT:
                return parse_district(raw)
            case OnboardingStep.EMPLOYMENT_TYPE:
                return parse_choice(EMPLOYMENT_TYPES, raw)
            case OnboardingStep.START_DATE:
                return parse_start_date(value, text, _today())
            case OnboardingStep.WAGE:
                return parse_wage(value, text, etype)
            case OnboardingStep.HOURS:
                return parse_hours(raw)
            case OnboardingStep.PAYMENT_SCHEDULE:
                return parse_choice(PAY_SCHEDULES, raw)
            case OnboardingStep.WEEKLY_HOLIDAYS:
                return parse_weekdays(value, text)
            case OnboardingStep.EMPLOYER:
                return parse_employer(raw)
        return None, "not_understood"

    def _apply(self, state: OnboardingState, step: OnboardingStep, value: Any) -> dict[str, Any]:
        """Store one parsed answer in the draft (validated against the employment schema first)."""
        if step == OnboardingStep.DISTRICT and isinstance(value, dict):
            state.answers[step] = value["district"]
            if "province" in value and OnboardingStep.PROVINCE not in state.answers:
                state.answers[OnboardingStep.PROVINCE] = value["province"]
            return {"district": value["district"], **({"province": value["province"]} if "province" in value else {})}
        if step == OnboardingStep.PROVINCE and isinstance(value, dict):
            state.answers[step] = value["province"]
            if OnboardingStep.DISTRICT not in state.answers:
                state.answers[OnboardingStep.DISTRICT] = value["district"]
            return {"province": value["province"], "district": value["district"]}
        if step == OnboardingStep.WAGE and isinstance(value, dict) and "period" not in value:
            return {}
        state.answers[step] = value
        state.skipped = [s for s in state.skipped if s != step]
        return {step.value: value}

    def _also(
        self, state: OnboardingState, step: OnboardingStep, text: str | None, *, voice: VoiceAnswer | None = None
    ) -> dict[str, Any]:
        """Keep details the worker volunteered for the NEXT question in the same breath (deterministic only):
        "1200 rozana" to the pay-type question also answers the wage question."""
        if not text:
            return {}
        extra: dict[str, Any] = {}
        # A known Pakistani city/district mentioned anywhere fills district + province (gazetteer, no model).
        if OnboardingStep.DISTRICT not in state.answers and (place := find_known_district(text)):
            extra.update(self._apply(state, OnboardingStep.PROVINCE, {"province": place[1], "district": place[0]}))
        if step == OnboardingStep.EMPLOYMENT_TYPE and OnboardingStep.WAGE not in state.answers:
            value, error = parse_wage(None, text, state.answers.get(OnboardingStep.EMPLOYMENT_TYPE))
            if error is None:
                extra.update(self._apply(state, OnboardingStep.WAGE, value))
        if voice is not None:
            for target, candidate in (
                (OnboardingStep.OCCUPATION, voice.occupation),
                (OnboardingStep.DISTRICT, voice.district),
                (OnboardingStep.WAGE, voice.wage),
            ):
                if target in state.answers or not candidate:
                    continue
                parsed, error = self._parse(target, None, candidate, state)
                if error is not None:
                    continue
                # A canonical option or number may differ from the wording of the utterance.
                spoken, spoken_error = self._parse(target, None, text, state)
                if grounded_span(candidate, text) or (spoken_error is None and spoken == parsed):
                    extra.update(self._apply(state, target, parsed))
        return extra

    def _model_allowed(self, state: OnboardingState) -> bool:
        return self.llm is not None and state.model_calls < MAX_MODEL_CALLS_PER_ONBOARDING

    async def _extract(
        self, text: str, step: OnboardingStep, state: OnboardingState, ctx: Any, *, current_only: bool = False
    ) -> tuple[dict[str, Any], int]:
        from haqmera.models.budget import BudgetedModel
        from haqmera.models.genai_client import GenAIClient

        assert self.llm is not None
        prompt = get_prompt("onboarding_extract.v1")
        params = {
            "tier": ModelTier.LIGHTWEIGHT,
            "system_instruction": prompt.system_instruction,
            "untrusted_input": prompt.pack(
                Language(state.answers.get(OnboardingStep.LANGUAGE, "ur")),
                current_question=step.value,
                current_text=text,
            ),
            "response_model": OnboardingExtraction,
            "max_output_tokens": 256,
        }
        before = int(ctx.snapshot().get("model_calls", 0)) if ctx is not None else 0

        def attempts() -> int:  # report what was really sent, including any provider attempt that failed
            return int(ctx.snapshot().get("model_calls", 0)) - before if ctx is not None else 1

        try:
            # One attempt only: if it fails, the worker is simply asked again (cheaper and faster than retrying).
            if isinstance(self.llm, GenAIClient):
                out = await self.llm.generate_structured(
                    **params, ctx=ctx, max_retries=0, allow_model_fallbacks=not current_only
                )
            else:
                llm = BudgetedModel(self.llm, ctx) if ctx is not None else self.llm
                out = await llm.generate_structured(**params)
        except ModelError:
            return {}, attempts()
        except (BudgetExceeded, DeadlineExceeded):
            if current_only:
                return {}, attempts()
            raise
        raw = out.value.model_dump(exclude={"corrections"}, exclude_none=True)
        grounded = {}
        for key, value in raw.items():
            if key == "weekly_holidays":
                grounded[key] = [item for item in value if grounded_span(item, text)]
            elif grounded_span(value, text):
                grounded[key] = value
            elif key == "province":
                province, _ = parse_province(value)
                if any(grounded_span(alias, text) for alias in PROVINCES.get(province, ())):
                    grounded[key] = value
        x = OnboardingExtraction.model_validate(grounded)
        candidates: dict[OnboardingStep, tuple[Any, str | None]] = {}
        if x.name:
            candidates[OnboardingStep.NAME] = parse_name(x.name)
        if x.occupation:
            candidates[OnboardingStep.OCCUPATION] = parse_occupation(x.occupation)
        if x.province:
            candidates[OnboardingStep.PROVINCE] = parse_province(x.province)
        if x.district:
            candidates[OnboardingStep.DISTRICT] = parse_district(x.district)
        if x.employment_type:
            candidates[OnboardingStep.EMPLOYMENT_TYPE] = parse_choice(EMPLOYMENT_TYPES, x.employment_type)
        if x.start_date:
            candidates[OnboardingStep.START_DATE] = parse_start_date(None, x.start_date, _today())
        if x.wage_amount:
            etype = candidates.get(
                OnboardingStep.EMPLOYMENT_TYPE, (state.answers.get(OnboardingStep.EMPLOYMENT_TYPE), None)
            )[0]
            candidates[OnboardingStep.WAGE] = parse_wage(None, f"{x.wage_amount} {x.wage_period or ''}", etype)
        if x.hours_per_day:
            candidates[OnboardingStep.HOURS] = parse_hours(x.hours_per_day)
        if x.payment_schedule:
            candidates[OnboardingStep.PAYMENT_SCHEDULE] = parse_choice(PAY_SCHEDULES, x.payment_schedule)
        if x.weekly_holidays:
            candidates[OnboardingStep.WEEKLY_HOLIDAYS] = parse_weekdays(None, " ".join(x.weekly_holidays))
        if x.employer_name:
            candidates[OnboardingStep.EMPLOYER] = parse_employer(x.employer_name)
        understood: dict[str, Any] = {}
        corrections = set(out.value.corrections)
        for target, (value, error) in candidates.items():
            if error is not None or value is None or (current_only and target != step):
                continue
            # Never silently replace a confirmed/earlier answer: only the asked step, unanswered steps, or an
            # explicit correction may be written.
            if target == step or target not in state.answers or target in corrections:
                understood.update(self._apply(state, target, value))
        return understood, attempts()

    # ------------------------------------------------------------------ presentation

    @staticmethod
    def _answer_label(step: OnboardingStep, value: Any, locale: Locale) -> str:
        options = copy.OPTIONS.get(step.value)
        if options is not None and value in options:
            return copy.option_label(step.value, value, locale)
        if step == OnboardingStep.DISTRICT and locale.direction == "rtl" and value in DISTRICTS:
            return next(alias for alias in DISTRICTS[value][1] if any("\u0600" <= ch <= "\u06ff" for ch in alias))
        if step == OnboardingStep.WAGE:
            return f"{money(value['amount'])} — {copy.option_label('wage_period', value['period'], locale)}"
        if step == OnboardingStep.START_DATE:
            day = date.fromisoformat(value["date"])
            return month_label(locale, day) if value.get("approximate") else day.strftime("%d-%m-%Y")
        if step == OnboardingStep.WEEKLY_HOLIDAYS:
            return "، ".join(copy.option_label("weekday", day, locale) for day in value or ["none"])
        return value

    def _display(self, state: OnboardingState, locale: Locale) -> dict[str, Any]:
        return {
            copy.pick(copy.FIELD_LABELS, step.value, locale): self._answer_label(step, state.answers[step], locale)
            for step in QUESTION_STEPS
            if step in state.answers
        }

    def _acknowledge(
        self, state: OnboardingState, step: OnboardingStep, locale: Locale, understood: dict[str, Any]
    ) -> str:
        if step not in state.answers:
            return copy.pick(copy.ACKNOWLEDGEMENTS, "skipped", locale)
        answer = state.answers[step]
        match step:
            case OnboardingStep.WAGE:
                return copy.pick(copy.ACKNOWLEDGEMENTS, "wage", locale).format(
                    amount=money(answer["amount"]),
                    period=copy.option_label("wage_period", answer["period"], locale).lower(),
                )
            case OnboardingStep.START_DATE if answer.get("approximate"):
                return copy.pick(copy.ACKNOWLEDGEMENTS, "approximate_start_date", locale).format(
                    value=month_label(locale, date.fromisoformat(answer["date"]))
                )
            case OnboardingStep.WEEKLY_HOLIDAYS if not answer:
                return copy.pick(copy.ACKNOWLEDGEMENTS, "no_weekly_holidays", locale)
        value = self._answer_label(step, answer, locale)
        if step == OnboardingStep.PROVINCE and (district := understood.get("district")):
            if state.answers.get(OnboardingStep.DISTRICT) == district:
                return copy.pick(copy.ACKNOWLEDGEMENTS, "province_and_district", locale).format(
                    value=value, district=self._answer_label(OnboardingStep.DISTRICT, district, locale)
                )
        key = "work_location" if step in (OnboardingStep.PROVINCE, OnboardingStep.DISTRICT) else step.value
        if step in (OnboardingStep.EMPLOYMENT_TYPE, OnboardingStep.PAYMENT_SCHEDULE):
            value = value.lower()
        return copy.pick(copy.ACKNOWLEDGEMENTS, key, locale).format(value=value)

    def _completed_turn(self, state: OnboardingState, locale: Locale) -> VersionedOnboardingTurn:
        name = state.answers.get(OnboardingStep.NAME)
        key = "completed" if name else "completed_without_name"
        acknowledgement = copy.pick(copy.ACKNOWLEDGEMENTS, key, locale).format(name=name)
        return self._turn(state, locale, acknowledgement=acknowledgement)

    def _turn(
        self,
        state: OnboardingState,
        fallback: Locale,
        *,
        error: str | None = None,
        understood: dict[str, Any] | None = None,
        acknowledgement: str | None = None,
        voice: bool = False,
        step: OnboardingStep | None = None,
    ) -> VersionedOnboardingTurn:
        locale = self._locale(state, fallback)
        step = step or (
            OnboardingStep.REVIEW
            if state.status in {OnboardingStatus.AWAITING_CONFIRMATION, OnboardingStatus.COMPLETED}
            else state.current_step
        )
        kind, group = _KIND[step]
        if state.status == OnboardingStatus.COMPLETED:
            question = copy.pick(copy.QUESTIONS, "completed", locale)
        else:
            question = copy.pick(copy.QUESTIONS, step.value, locale)
        message = copy.pick(copy.ERRORS, error, locale) if error is not None else None
        if message and not voice:
            question = f"{message} {question}" if error != "wage_period" else message
        options: list[ChoiceOption] = []
        if group is not None:
            options = [ChoiceOption(value=k, label=copy.option_label(group, k, locale)) for k in copy.OPTIONS[group]]
        answered = sum(1 for s in QUESTION_STEPS if s in state.answers or s in state.skipped)
        spoken = question
        if step == OnboardingStep.REVIEW and state.status == OnboardingStatus.AWAITING_CONFIRMATION:
            spoken = self._review_readback(state, locale)
        spoken = " ".join(part for part in (acknowledgement, message if voice else None, spoken) if part)
        turn = VersionedOnboardingTurn(
            status=state.status,
            step=step,
            question=question,
            speak_text=for_speech(spoken),
            acknowledgement=acknowledgement,
            input_kind=kind,
            options=options,
            optional=step in OPTIONAL_STEPS,
            answered=answered,
            total=len(QUESTION_STEPS),
            summary=self._display(state, locale) if step == OnboardingStep.REVIEW or answered else {},
            error=message,
            understood=understood or {},
            localisation=localisation(locale.language, locale.script),
        )
        turn._revision = state.version
        return turn

    def _review_readback(self, state: OnboardingState, locale: Locale) -> str:
        parts = []
        for step in QUESTION_STEPS:
            if step not in state.answers:
                continue
            answer = state.answers[step]
            value = self._answer_label(step, answer, locale)
            if step == OnboardingStep.WAGE:
                value = copy.pick(copy.VOICE_REVIEW_WAGE, "wage", locale).format(
                    amount=money(answer["amount"]),
                    period=copy.option_label("wage_period", answer["period"], locale).lower(),
                )
            if step == OnboardingStep.START_DATE and answer.get("approximate"):
                value = month_label(locale, date.fromisoformat(answer["date"]))
            label = copy.pick(copy.FIELD_LABELS, step.value, locale)
            parts.append(copy.pick(copy.VOICE_REVIEW_FIELD, "field", locale).format(label=label, value=value))
        parts.append(copy.pick(copy.QUESTIONS, "review", locale))
        return " ".join(parts)

    # ------------------------------------------------------------------ persistence (confirmed only)

    async def _persist(
        self, user_id: str, state: OnboardingState, locale: Locale, consents: dict[Consent, bool]
    ) -> None:
        a = state.answers
        wage = a.get(OnboardingStep.WAGE) or {}
        start = (a.get(OnboardingStep.START_DATE) or {}).get("date")
        try:
            details = EmploymentDetails(
                occupation=a.get(OnboardingStep.OCCUPATION),
                employment_type=a.get(OnboardingStep.EMPLOYMENT_TYPE),
                province=a.get(OnboardingStep.PROVINCE),
                district=a.get(OnboardingStep.DISTRICT),
                start_date=date.fromisoformat(start) if start else None,
                wage_amount_pkr=wage.get("amount"),
                wage_period=wage.get("period"),
                hours_per_day=a.get(OnboardingStep.HOURS),
                payment_schedule=a.get(OnboardingStep.PAYMENT_SCHEDULE),
                weekly_holidays=a.get(OnboardingStep.WEEKLY_HOLIDAYS),
                employer_name=a.get(OnboardingStep.EMPLOYER),
            )
        except ValidationError:
            raise InvalidRequest() from None
        from haqmera.assistant.employment import save_employment

        language = Language(a.get(OnboardingStep.LANGUAGE, locale.language))

        async def approve(tx: _Transaction) -> None:
            await self.check_revision(tx, state)
            profile = WorkerProfile.model_validate(await tx.read("profile", DOC))
            raw = await tx.read("preferences", DOC)
            prefs = effective_preferences(Preferences.model_validate(raw) if raw is not None else None, profile)
            prefs.updated_at = state.updated_at
            prefs.recommended_features = recommend_features(prefs, onboarded=True)
            tx.write("preferences", DOC, prefs)
            tx.write("onboarding", DOC, state.model_copy(update={"version": state.version + 1}))

        await save_employment(
            self.repo,
            Principal(user_id, "onboarding"),
            details,
            onboarding_profile=ProfilePatch(
                display_name=a.get(OnboardingStep.NAME),
                preferred_language=language,
                preferred_script=locale.script if language == Language.URDU else Script.NATIVE,
                onboarding_completed=True,
            ),
            stage_onboarding=approve,
            onboarding_consents=consents,
        )
        try:
            for key, value in (
                ("name", a.get(OnboardingStep.NAME)),
                ("occupation", a.get(OnboardingStep.OCCUPATION)),
                ("district", a.get(OnboardingStep.DISTRICT)),
            ):
                if value:
                    await store.record_fact(self.repo, user_id, key, str(value), "onboarding")
        except (Unavailable, NotFound):
            pass


def mirror_to_profile(e: EmploymentProfile) -> EmploymentInfo:
    """Keep the Phase 1 profile's employment block (used by the wage calculator) in sync with the primary job."""
    basis = {"daily": PayBasis.DAILY, "monthly": PayBasis.MONTHLY}.get(e.wage_period or "", None)
    if e.employment_type == "piece_rate":
        basis = PayBasis.PIECE_RATE
    rate = e.wage_amount_pkr
    if e.wage_period == "weekly" and rate is not None:
        # Per-day rate only when the worker told us their days off; otherwise leave it unknown (never assume).
        if e.weekly_holidays is not None and len(e.weekly_holidays) < 7:
            basis, rate = PayBasis.DAILY, (rate / (7 - len(e.weekly_holidays))).quantize(rate.__class__("0.01"))
        else:
            basis, rate = None, None
    occupation = copy.OPTIONS["occupation"].get(e.occupation or "", (e.occupation,) * 4)[3] if e.occupation else None
    return EmploymentInfo(
        occupation=occupation,
        employer_name=e.employer_name,
        province=e.province.value if e.province else None,
        city=e.district,
        pay_basis=basis,
        agreed_rate_pkr=rate,
        standard_hours_per_day=e.hours_per_day,
        overtime_multiplier=e.overtime_multiplier,
        start_date=e.start_date,
    )
