"""One bounded audio understanding turn for the existing onboarding draft."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from typing import Any, Literal

from google.genai import types
from pydantic import ConfigDict, Field, ValidationError

from haqmera.assistant import copy
from haqmera.assistant.onboarding import (
    QUESTION_STEPS,
    OnboardingService,
    OnboardingState,
    VersionedOnboardingTurn,
    VoiceAnswer,
    _today,
)
from haqmera.assistant.parsing import job_given_as_name, name_given_as_job
from haqmera.assistant.preferences import get_preferences
from haqmera.core.interfaces import StructuredOutput
from haqmera.core.localization import Locale
from haqmera.models.budget import BudgetedModel
from haqmera.models.errors import ModelError
from haqmera.models.genai_client import GenAIClient
from haqmera.prompts.registry import get_prompt
from haqmera.runtime.context import RequestExecutionContext
from haqmera.runtime.errors import BudgetExceeded, Conflict, DeadlineExceeded, InvalidRequest, RuntimeFailure
from haqmera.schemas.assistant import OnboardingRespondRequest, OnboardingStatus, OnboardingStep
from haqmera.schemas.common import ErrorCode, Language, StrictModel
from haqmera.schemas.registry import ModelTier
from haqmera.tools.number_parser import grounded_span, normalize_text
from haqmera.voice.audio import UnsupportedAudio, duration_ms
from haqmera.voice.confirm import decision
from haqmera.voice.stt import SpeechToText, Transcript, recognition_reservation

MAX_VOICE_MODEL_CALLS_PER_ONBOARDING = 40
MAX_ONBOARDING_AUDIO_SECONDS = 15
_UNDERSTANDING_TIMEOUT_SECONDS = 4.0
# The free Gemini tier sometimes stalls for seconds on one request; a second model raced after this delay
# answers instead, so a worker rarely waits for the full timeout.
_BACKUP_DELAY_SECONDS = 1.0
_MIN_WORDS_TO_SWITCH_LANGUAGE = 3
# Once Cloud Speech-to-Text has the words, a stalled Gemini call may only add this much delay.
_GRACE_AFTER_TRANSCRIPT_SECONDS = 1.5


async def _first_success[T](primary: Callable[[], Awaitable[T]], backup: Callable[[], Awaitable[T]] | None) -> T:
    tasks = [asyncio.ensure_future(primary())]
    try:
        done, _ = await asyncio.wait(tasks, timeout=_BACKUP_DELAY_SECONDS)
        if backup is not None and (not done or tasks[0].exception() is not None):
            tasks.append(asyncio.ensure_future(backup()))
        failure: BaseException | None = None
        pending = set(tasks)
        while pending:
            finished, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            for task in finished:
                if task.exception() is None:
                    return task.result()
                failure = task.exception()
        assert failure is not None
        raise failure
    finally:
        for task in tasks:
            task.cancel()


# The profile review is a natural yes: "جی ہاں، سب درست ہے" approves, but any negation or
# correction word makes it unclear. The wage ledger keeps its stricter exact-phrase check.
_YES_WORDS = frozenset("yes yeah haan han ji jee ہاں جی جِی ہا ہاں جی".split())
_AFFIRM_WORDS = _YES_WORDS | frozenset(
    "sab sub sb theek thik theak sahi durust drust correct right fine ok okay all everything is it its "
    "that s thats hai he ae ay ہے اے ہیں نیں سب ٹھیک درست صحیح سہی بالکل بلکل all-good please save "
    "کر دو کرو کر لو لو دیو محفوظ".split()
)
_NEGATIVE = re.compile(
    r"\b(?:no|not|nahi|nahin|nai|galat|ghalat|wrong|change|badal)\b|نہیں|نئیں|نئی|(?<!\w)نہ(?!\w)|غلط|بدل"
)
_SKIP = re.compile(
    r"\bskip\b|(?:سوال|سوا|جواب|swal|sawal).{0,12}(?:چھوڑ|چھوڈ|چھڈ|چھڑ|چھوٹ|chhor|chor|chhad|chad)"
    r"|(?:چھوڑ|چھڈ|چھڑ|چھوٹ) (?:دیں|دو|دیو|دیئو)\s*[۔.!]?$"
    # "Next question" / "move on": the worker wants to go past this question.
    r"|\bnext (?:question|one)\b|\bmove on\b|\b(?:agla|agle|aglay) (?:sawal|swal)\b"
    r"|(?:اگلا|اگلے|اگلی|اگلہ) (?:سوال|سوا|پر|تے)|آگے (?:چل|بڑھ|جا)"
)
# "Go back" / "the previous question": return to the last answered question.
_GO_BACK = re.compile(
    r"\bgo back\b|\b(?:previous|last) (?:question|answer)\b|\b(?:pichla|pichle|pichhla|pichhle) (?:sawal|swal|jawab)\b"
    r"|\bwapas\b|(?:پچھلا|پچھلے|پچھلی|پیچھلے|پیچھے والا|پیچھے والے) (?:سوال|سوا|جواب)|واپس (?:جا|چل|لے)|پیچھے (?:جا|چل)"
)
# Explicit "change it" words, in addition to the negatives, for a correction of an earlier answer.
_CHANGE = re.compile(r"\b(?:change|correct|edit|update|fix|badal\w*|tabdeel)\b|بدل|تبدیل|ٹھیک کر|درست کر|صحیح کر|غلط")
# Free-text answers accept almost any words, so a correction there is read as a correction, not as the answer.
_FREE_TEXT_STEPS = frozenset({OnboardingStep.NAME, OnboardingStep.OCCUPATION, OnboardingStep.EMPLOYER})
# Field words for a spoken review correction ("no, my city is Multan", "میری دیہاڑی غلط ہے").
# Checked in order: specific phrases before broad ones ("کام کے گھنٹے" is hours, not occupation).
_FIELD_WORDS: tuple[tuple[OnboardingStep, re.Pattern[str]], ...] = tuple(
    (step, re.compile(pattern, re.IGNORECASE))
    for step, pattern in (
        (OnboardingStep.HOURS, r"\b(?:hours?|ghante|ghantay)\b|گھنٹے|گھنٹا|گھنٹیاں"),
        (OnboardingStep.WEEKLY_HOLIDAYS, r"\b(?:holidays?|day off|chutti|chhutti)\b|چھٹی|چھٹیاں|چھُٹی"),
        (OnboardingStep.START_DATE, r"\b(?:start(?:ed|ing)?(?: date)?|shuru)\b|شروع|تاریخ"),
        (
            OnboardingStep.PAYMENT_SCHEDULE,
            r"\b(?:pay(?:ment)? (?:day|schedule)|paid (?:every|on))\b"
            r"|ادائیگی کا دن|پیسے کب|پیسے کدوں",
        ),
        (
            OnboardingStep.WAGE,
            r"\b(?:wages?|pay|salary|rate|tankhwah|tankhah|ujrat|dihari|mazdoori)\b"
            r"|اجرت|تنخواہ|دیہاڑی|مزدوری|رقم",
        ),
        (OnboardingStep.EMPLOYMENT_TYPE, r"\b(?:employment type|job type)\b|ملازمت کی قسم|کام کی قسم|کم دی قسم"),
        (OnboardingStep.EMPLOYER, r"\b(?:employer|boss|company|malik|seth)\b|مالک|آجر|سیٹھ|کمپنی|ٹھیکیدار"),
        (OnboardingStep.DISTRICT, r"\b(?:city|district|town|shehar|shahar|zila)\b|شہر|ضلع|ضِلع"),
        (OnboardingStep.PROVINCE, r"\b(?:province|soobah|suba)\b|صوبہ|صوبے"),
        (OnboardingStep.NAME, r"\b(?:name|naam|naa)\b|نام|ناں"),
        (OnboardingStep.OCCUPATION, r"\b(?:occupation|job|work|kaam|pesha)\b|پیشہ|کام|کم"),
    )
)

_VALUE_IN_CORRECTION = frozenset(
    {
        OnboardingStep.DISTRICT,
        OnboardingStep.PROVINCE,
        OnboardingStep.WAGE,
        OnboardingStep.HOURS,
        OnboardingStep.PAYMENT_SCHEDULE,
        OnboardingStep.WEEKLY_HOLIDAYS,
        OnboardingStep.EMPLOYMENT_TYPE,
    }
)
_CORRECTION_OPENER = re.compile(
    r"^(?:(?:no|nahi|nahin|nai|wrong|galat|ghalat|نہیں|نئیں|نئی|غلط(?: ہے| اے)?)[\s,،.!۔]+)+", re.IGNORECASE
)


def review_approval(heard: str) -> bool:
    """True only for a plain spoken yes, optionally followed by approving words."""
    text = normalize_text(heard)
    if _NEGATIVE.search(text):
        return False
    words = re.sub(r"[.,،۔!?؟؛:'\"]", " ", text).split()
    return bool(words) and words[0] in _YES_WORDS and all(w in _AFFIRM_WORDS for w in words)


def asks_to_skip(heard: str) -> bool:
    return bool(_SKIP.search(normalize_text(heard)))


def previous_step(state: OnboardingState, step: OnboardingStep) -> OnboardingStep | None:
    """The last question before ``step`` that already has an answer."""
    if step not in QUESTION_STEPS:
        earlier = list(QUESTION_STEPS)
    else:
        earlier = QUESTION_STEPS[: QUESTION_STEPS.index(step)]
    answered = [s for s in earlier if s in state.answers or s in state.skipped]
    return answered[-1] if answered else None


def earlier_correction(heard: str, step: OnboardingStep, state: OnboardingState) -> OnboardingStep | None:
    """An earlier answer the worker asks to change while a later question is open.

    "نہیں، میری دیہاڑی روزانہ 1200 ہے" asked at the hours question names the wage; "پچھلا سوال" goes back one.
    """
    text = normalize_text(heard)
    if not text or step in {OnboardingStep.REVIEW, OnboardingStep.LANGUAGE}:
        return None
    if _NEGATIVE.search(text) or _CHANGE.search(text):
        named = next((s for s, words in _FIELD_WORDS if words.search(text)), None)
        if named is not None and named != step and named in state.answers:
            return named
    if _GO_BACK.search(text):
        return previous_step(state, step)
    return None


def review_correction(heard: str) -> OnboardingStep | None:
    """The field a spoken review correction names: a negation or change word plus a field word."""
    text = normalize_text(heard)
    if not _NEGATIVE.search(text):
        return None
    return next((step for step, words in _FIELD_WORDS if words.search(text)), None)


class VoiceUnderstanding(StrictModel):
    model_config = ConfigDict(strict=True)

    heard: str = Field(max_length=300)
    no_speech: bool
    intent: Literal["answer", "skip", "correct_previous", "repeat_question", "unclear"]
    answer: str | None = Field(default=None, max_length=120)
    correct_step: OnboardingStep | None = None
    occupation: str | None = Field(default=None, max_length=80)
    district: str | None = Field(default=None, max_length=60)
    wage: str | None = Field(default=None, max_length=40)
    spoken_language: Language | None = None


class VoiceUnavailable(RuntimeFailure):
    error_code = ErrorCode.MODEL_UNAVAILABLE

    def __init__(self, locale: Locale) -> None:
        self.message = copy.pick(copy.ERRORS, "voice_unavailable", locale)
        super().__init__()


class OnboardingVoice:
    def __init__(self, onboarding: OnboardingService, stt: SpeechToText) -> None:
        self.onboarding = onboarding
        self.stt = stt

    async def respond(
        self,
        audio: bytes,
        content_type: str,
        step: OnboardingStep | None,
        ctx: RequestExecutionContext,
        *,
        if_match: str | None,
    ) -> VersionedOnboardingTurn:
        service = self.onboarding
        principal = ctx.principal
        state = await service._state(principal.user_id)
        service._check_etag(state, if_match)
        if state.status == OnboardingStatus.COMPLETED:
            raise Conflict()
        step = step or state.current_step
        if step == OnboardingStep.REVIEW and state.status != OnboardingStatus.AWAITING_CONFIRMATION:
            raise InvalidRequest()
        prefs = await get_preferences(service.repo, principal.user_id)
        locale = service._locale(state, Locale(prefs.language, prefs.script))

        mime = content_type.partition(";")[0].strip().lower()
        if mime not in {"audio/webm", "audio/ogg", "application/ogg"}:
            raise UnsupportedAudio()
        measured = duration_ms(
            audio,
            mime,
            max_bytes=self.stt.settings.max_audio_bytes,
            max_seconds=min(self.stt.settings.max_audio_seconds, MAX_ONBOARDING_AUDIO_SECONDS),
        )
        result = None
        transcript: Transcript | None = None
        # Cloud Speech-to-Text (steady ~1 s) runs beside Gemini (fast or very slow on the free tier). When its
        # words already answer the question for the deterministic parsers, the reply does not wait for Gemini.
        listening = asyncio.ensure_future(self._cloud_transcript(audio, measured, locale, ctx))
        understanding = None
        if service.llm is not None and state.voice_model_calls < MAX_VOICE_MODEL_CALLS_PER_ONBOARDING:
            # Reserve durably before sending audio. A stale writer cannot use the same slot or
            # apply an answer to a question superseded while the provider was working.
            ctx.check_deadline()
            state.voice_model_calls += 1
            await service._save(state)
            mime = "audio/ogg" if mime == "application/ogg" else mime
            question = service._turn(state, locale, step=step)
            understanding = asyncio.ensure_future(self._bounded_understanding(audio, mime, measured, question, ctx))
        try:
            pending: set[asyncio.Future] = {task for task in (listening, understanding) if task is not None}
            while pending:
                done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                if listening in done:
                    transcript = listening.result()
                    if transcript is not None and self._answers_directly(step, transcript.text, state):
                        break
                    if transcript is not None and understanding is not None and not understanding.done():
                        # The words are in hand: give Gemini only a short grace period, then reply from them.
                        await asyncio.wait({understanding}, timeout=_GRACE_AFTER_TRANSCRIPT_SECONDS)
                        if understanding.done() and understanding.result() is not None:
                            result, transcript = understanding.result(), None
                        break
                if understanding is not None and understanding in done:
                    result = understanding.result()
                    if result is not None:
                        transcript = None
                        break
        finally:
            for task in (listening, understanding):
                if task is not None and not task.done():
                    task.cancel()

        if (
            result is not None
            and result.spoken_language is not None
            and result.spoken_language != locale.language
            and not result.no_speech
            and len(result.heard.split()) >= _MIN_WORDS_TO_SWITCH_LANGUAGE
        ):
            # Reply in the language the worker actually speaks, not the language the screen was opened in.
            state.answers[OnboardingStep.LANGUAGE] = result.spoken_language.value
            await service._save(state)
            locale = Locale(result.spoken_language, locale.script)

        revision = f'"{state.version}"'
        correction = (
            review_correction(result.heard)
            if step == OnboardingStep.REVIEW and result is not None and not result.no_speech
            else None
        )
        if result is None and transcript is not None:
            turn = await self._from_transcript(transcript, state, step, locale, ctx)
        elif result is None:
            turn = await self._fallback(audio, content_type, measured, state, step, locale, ctx)
        elif correction is not None and result.intent != "correct_previous":
            turn = await self._correction(state, step, correction, locale, result.heard)
        elif (
            not result.no_speech
            and result.intent != "skip"
            and (earlier := self._earlier(state, step, result.heard, result.answer)) is not None
        ):
            # "No, my wage is 1200 a day" while a later question is open: change that answer, then carry on.
            turn = await self._correction(state, step, earlier, locale, result.heard)
        elif result.no_speech or result.intent == "unclear" or not result.heard:
            turn = service._turn(state, locale, error="voice_unclear", voice=True, step=step)
        elif result.intent == "repeat_question":
            turn = service._turn(state, locale, step=step)
            if turn.step != OnboardingStep.REVIEW:
                turn.speak_text = turn.question
        elif result.intent == "correct_previous":
            target = result.correct_step or (previous_step(state, step) if step != OnboardingStep.REVIEW else None)
            turn = await self._correction(state, step, target, locale, result.heard)
        elif step != OnboardingStep.REVIEW and asks_to_skip(result.heard) and result.intent != "correct_previous":
            # A spoken "skip this question" is never stored as an answer, even if the model read it as one.
            turn = await service.respond(
                principal,
                OnboardingRespondRequest(step=step, skip=True),
                ctx,
                if_match=revision,
                voice=VoiceAnswer(result.heard),
            )
        elif result.intent == "skip" and step == OnboardingStep.REVIEW:
            turn = service._turn(state, locale, error="voice_cannot_skip", voice=True)
        elif step == OnboardingStep.REVIEW:
            approved = review_approval(result.heard)
            turn = self._review(state, locale, "yes" if approved else result.answer, approved or None)
        elif result.intent == "skip":
            turn = await service.respond(
                principal,
                OnboardingRespondRequest(step=step, skip=True),
                ctx,
                if_match=revision,
                voice=VoiceAnswer(result.heard),
            )
        elif (step == OnboardingStep.NAME and job_given_as_name(result.answer, result.heard)) or (
            step == OnboardingStep.OCCUPATION and name_given_as_job(result.answer, result.heard)
        ):
            turn = service._turn(state, locale, error="voice_unclear", voice=True, step=step)
        else:
            turn = await service.respond(
                principal,
                OnboardingRespondRequest(step=step, value=result.answer or ""),
                ctx,
                if_match=revision,
                voice=VoiceAnswer(result.heard, result.occupation, result.district, result.wage),
            )
        if turn.etag == revision:
            service._check_etag(await service._state(principal.user_id), revision)
        heard = turn.heard
        if result is not None:
            heard = None if result.no_speech else result.heard or None
        return turn.model_copy(update={"heard": heard, "model_calls": ctx.snapshot()["model_calls"]})

    async def _understand(
        self,
        audio: bytes,
        mime: str,
        measured: int,
        question: VersionedOnboardingTurn,
        ctx: RequestExecutionContext,
    ) -> VoiceUnderstanding:
        llm = self.onboarding.llm
        assert llm is not None
        prompt = get_prompt("onboarding_voice.v1")
        options = {option.value: option.label for option in question.options}
        if question.step == OnboardingStep.REVIEW:
            options = {"yes": "approve", "no": "change"}
        details = prompt.pack(
            question.localisation.language,
            question.localisation.script,
            step=question.step.value,
            question=question.question,
            options=options,
            optional=question.optional,
            pakistan_date=_today().isoformat(),
        )
        args = {
            "tier": ModelTier.LIGHTWEIGHT,
            "system_instruction": prompt.system_instruction,
            "untrusted_input": [types.Part.from_bytes(data=audio, mime_type=mime), types.Part.from_text(text=details)],
            "response_model": VoiceUnderstanding,
            "max_output_tokens": 256,
        }
        if isinstance(llm, GenAIClient):
            client = llm

            def call(model: str | None = None) -> Callable[[], Awaitable[StructuredOutput[VoiceUnderstanding]]]:
                return lambda: client.generate_structured(
                    **args, ctx=ctx, max_retries=0, allow_model_fallbacks=False, audio_duration_ms=measured, model=model
                )

            backup = client.settings.voice_backup_model
            race = backup and backup != client.model_for(ModelTier.LIGHTWEIGHT)
            output = await _first_success(call(), call(backup) if race else None)
        else:
            output = await BudgetedModel(llm, ctx).generate_structured(**args)
        return output.value

    async def _bounded_understanding(
        self, audio: bytes, mime: str, measured: int, question: VersionedOnboardingTurn, ctx: RequestExecutionContext
    ) -> VoiceUnderstanding | None:
        try:
            async with asyncio.timeout(min(_UNDERSTANDING_TIMEOUT_SECONDS, ctx.remaining_seconds())):
                return await self._understand(audio, mime, measured, question, ctx)
        except (ModelError, BudgetExceeded, DeadlineExceeded, TimeoutError, ValidationError):
            return None

    async def _cloud_transcript(
        self, audio: bytes, measured: int, locale: Locale, ctx: RequestExecutionContext
    ) -> Transcript | None:
        try:
            ctx.reserve_tool_cost(recognition_reservation(measured))
            ctx.charge_tool("voice_transcribe")
            transcript = await self.stt._transcribe_cloud(audio, locale.language, measured, ctx)
        except (ModelError, BudgetExceeded, DeadlineExceeded, TimeoutError):
            return None
        return transcript if transcript.status == "ok" and transcript.text.strip() else None

    def _earlier(
        self, state: OnboardingState, step: OnboardingStep, heard: str | None, answer: str | None = None
    ) -> OnboardingStep | None:
        """An earlier answer to change, unless the words plainly answer the open question instead."""
        if not heard:
            return None
        target = earlier_correction(heard, step, state)
        if target is None:
            return None
        text = normalize_text(heard)
        if step not in _FREE_TEXT_STEPS and not _GO_BACK.search(text) and not _CHANGE.search(text):
            # "No holiday, Sunday" at the holiday question is an answer; only read a plain negative as a
            # correction when the open question cannot be answered from the same words.
            for words in (answer, heard):
                if words and self.onboarding._parse(step, None, words, state)[1] is None:
                    return None
        return target

    def _answers_directly(self, step: OnboardingStep, text: str, state: OnboardingState) -> bool:
        if self._earlier(state, step, text) is not None:
            return True
        if step == OnboardingStep.REVIEW:
            return review_correction(text) is not None or review_approval(text) or decision(text, None) is not None
        if asks_to_skip(text):
            return True
        value, error = self.onboarding._parse(step, None, text, state)
        if error is not None:
            return False
        return step not in {OnboardingStep.NAME, OnboardingStep.EMPLOYER} or grounded_span(value, text)

    async def _fallback(
        self,
        audio: bytes,
        content_type: str,
        measured: int,
        state: OnboardingState,
        step: OnboardingStep,
        locale: Locale,
        ctx: RequestExecutionContext,
    ) -> VersionedOnboardingTurn:
        service = self.onboarding
        try:
            ctx.reserve_tool_cost(recognition_reservation(measured))
            transcript = await self.stt.transcribe(audio, content_type, locale.language, ctx)
        except (ModelError, BudgetExceeded, DeadlineExceeded, TimeoutError):
            raise VoiceUnavailable(locale) from None
        if transcript.status == "error":
            raise VoiceUnavailable(locale)
        if transcript.status == "no_speech" or not transcript.text:
            return service._turn(state, locale, error="voice_unclear", voice=True)
        return await self._from_transcript(transcript, state, step, locale, ctx)

    async def _from_transcript(
        self,
        transcript: Transcript,
        state: OnboardingState,
        step: OnboardingStep,
        locale: Locale,
        ctx: RequestExecutionContext,
    ) -> VersionedOnboardingTurn:
        service = self.onboarding
        heard = transcript.text[:300]
        if step == OnboardingStep.REVIEW:
            correction = review_correction(heard)
            if correction is not None:
                turn = await self._correction(state, step, correction, locale, heard)
            else:
                recognized = decision(transcript.text, transcript.confidence)
                if (
                    recognized is None
                    and (transcript.confidence is None or transcript.confidence >= 0.8)
                    and review_approval(transcript.text)
                ):
                    recognized = True
                canonical = "yes" if recognized is True else "no" if recognized is False else None
                turn = self._review(state, locale, canonical, recognized)
        elif (earlier := self._earlier(state, step, heard)) is not None:
            turn = await self._correction(state, step, earlier, locale, heard)
        else:
            text = transcript.text[:500]
            request = (
                OnboardingRespondRequest(step=step, skip=True)
                if asks_to_skip(text)
                else OnboardingRespondRequest(step=step, text=text)
            )
            turn = await service.respond(
                ctx.principal,
                request,
                ctx,
                if_match=f'"{state.version}"',
                voice=VoiceAnswer(text),
            )
        return turn.model_copy(update={"heard": heard})

    def _corrected_value(self, state: OnboardingState, target: OnboardingStep, heard: str) -> Any | None:
        """The new value a spoken correction already contains, when it can be read without guessing."""
        if target not in _VALUE_IN_CORRECTION or not heard:
            return None
        text = _CORRECTION_OPENER.sub("", " ".join(heard.split())).strip()
        value, error = self.onboarding._parse(target, None, text, state)
        if error is not None or value is None:
            return None
        if target == OnboardingStep.DISTRICT and not (isinstance(value, dict) and value.get("province")):
            return None  # only a recognised district; an unknown place is asked again
        return value

    async def _correction(
        self,
        state: OnboardingState,
        step: OnboardingStep,
        target: OnboardingStep | None,
        locale: Locale,
        heard: str = "",
    ) -> VersionedOnboardingTurn:
        service = self.onboarding
        key = "choose_correction"
        if target is not None and target != step and target in state.answers:
            fixed = self._corrected_value(state, target, heard)
            if fixed is not None:
                # "No, my city is Multan": the new value is in the sentence, so store it and read the review again.
                understood = service._apply(state, target, fixed)
                state.current_step = service._next(state)
                state.status = (
                    OnboardingStatus.AWAITING_CONFIRMATION
                    if state.current_step == OnboardingStep.REVIEW
                    else OnboardingStatus.IN_PROGRESS
                )
                await service._save(state)
                acknowledgement = service._acknowledge(state, target, locale, understood)
                turn = service._turn(state, locale, understood=understood, acknowledgement=acknowledgement)
                return turn.model_copy(update={"review_decision": "change"}) if step == OnboardingStep.REVIEW else turn
            state.current_step = target
            state.status = OnboardingStatus.IN_PROGRESS
            await service._save(state)
            key = "correction"
        label = copy.pick(copy.FIELD_LABELS, target.value, locale) if key == "correction" and target else ""
        turn = service._turn(
            state, locale, acknowledgement=copy.pick(copy.VOICE_ACKNOWLEDGEMENTS, key, locale).format(label=label)
        )
        return turn.model_copy(update={"review_decision": "change"}) if step == OnboardingStep.REVIEW else turn

    def _review(
        self, state: OnboardingState, locale: Locale, answer: str | None, recognized: bool | None
    ) -> VersionedOnboardingTurn:
        service = self.onboarding
        if answer == "yes" and recognized is True:
            # The review asks for explicit consent to save both categories. The client may
            # submit that consent to /onboarding/confirm with this turn's ETag, approved=true,
            # and store_profile_details=true and store_employment_details=true in consents.
            # Voice review alone never writes either the profile or employment record.
            return service._turn(state, locale).model_copy(update={"review_decision": "approve"})
        if answer in {"no", "change"}:
            acknowledgement = copy.pick(copy.VOICE_ACKNOWLEDGEMENTS, "choose_correction", locale)
            return service._turn(state, locale, acknowledgement=acknowledgement).model_copy(
                update={"review_decision": "change"}
            )
        return service._turn(state, locale, error="voice_unclear", voice=True)
