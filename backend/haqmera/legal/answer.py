"""Answer from a bounded set of verified provisions, with an offline fallback."""

import asyncio
import re
from collections.abc import Mapping
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Protocol

from pydantic import Field, ValidationError, model_validator

from haqmera.core.interfaces import ExecutionContext, LLMClient
from haqmera.core.localization import Locale
from haqmera.legal.copy import render_copy
from haqmera.legal.jurisdiction import jurisdictions_in_question
from haqmera.legal.registry import LegalRegistry, load_registry, resolve_legal_topic
from haqmera.models.budget import BudgetedModel
from haqmera.models.errors import ModelError
from haqmera.models.genai_client import GenAIClient
from haqmera.prompts.registry import Prompt
from haqmera.rights_copy import jurisdiction_text, matches_reply_script, rights_text, topic_text
from haqmera.runtime.errors import BudgetExceeded
from haqmera.schemas.common import Language, StrictModel, pakistan_today
from haqmera.schemas.diary import CalculationStatus
from haqmera.schemas.registry import ModelTier
from haqmera.schemas.rights import (
    Citation,
    ClaimKind,
    Jurisdiction,
    LegalTopic,
    RetrievedProvision,
    RightsAnswer,
    RightsClaim,
    VerificationStatus,
)
from haqmera.tools.number_parser import normalize_text


class SearchRegistry(Protocol):
    def search(
        self,
        query: str,
        *,
        jurisdictions: tuple[Jurisdiction, ...],
        topics: tuple[LegalTopic, ...],
        on_date: date,
        limit: int,
    ) -> list[RetrievedProvision]: ...


class CandidateAnswer(StrictModel):
    provision_ids: list[str] = Field(max_length=5)
    guidance: str | None = Field(default=None, max_length=650)

    @model_validator(mode="before")
    @classmethod
    def read_legacy_selection(cls, data: object) -> object:
        # Offline replays can still supply the old payload. Its legal prose and quotes have no effect.
        if not isinstance(data, dict) or set(data) != {"claims"} or not isinstance(data["claims"], list):
            return data
        ids = []
        guidance = None
        for claim in data["claims"][:8]:
            if not isinstance(claim, dict):
                continue
            if claim.get("kind") == ClaimKind.GENERAL_GUIDANCE:
                guidance = claim.get("text")
            if claim.get("kind") == ClaimKind.VERIFIED_PROVISION and isinstance(claim.get("citations"), list):
                for citation in claim["citations"][:5]:
                    if isinstance(citation, dict) and isinstance(key := citation.get("provision_id"), str):
                        ids.append(key)
        return {"provision_ids": list(dict.fromkeys(ids))[:5], "guidance": guidance}


_CONTEXT_FIELDS = frozenset({"province", "occupation", "employment_type", "terms", "ledger_summary"})
_ISO_DATE = re.compile(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)", re.ASCII)
_DATE_CONTEXT = re.compile(
    r"(?<!\w)(?:(?:in|for|on|during|as of|since|before|after|from|until|saal|san|سن|سال)\s+(?:19|20)\d{2}\b"
    r"|(?:19|20)\d{2}\s+(?:minimum|wages?|کی|کے|دی|دے|میں|وچ|mein|me|wich|ki|ke|da|de)\b"
    r"|(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?"
    r"|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+(?:19|20)\d{2}\b"
    r"|\d{1,2}[/-]\d{1,2}[/-](?:19|20)\d{2}\b|(?:19|20)\d{2}/\d{1,2}/\d{1,2}\b"
    r"|last year|previous year|pichl[ae] saal|گزشتہ سال|پچھلے سال|پچھلا سال|پچھلے ورھے)(?!\w)"
)
_ANSWER_PROMPT = Prompt(
    "rights_answer.v2",
    "Select the supplied provision IDs most relevant to the question and workplace, in order of relevance.",
    (),
    "CandidateAnswer with provision_ids and optional guidance",
    "Return only IDs from retrieved_provisions. Never write, translate or summarize a law. "
    "For optional general guidance, choose wording from guidance_options in the requested reply script. "
    "Use an empty selection if unsure.",
)


def _eligible(item: RetrievedProvision, jurisdictions: tuple[Jurisdiction, ...], today: date) -> bool:
    citation = item.citation
    return (
        citation.verification_status == VerificationStatus.VERIFIED
        and citation.official_url is not None
        and citation.last_verified is not None
        and citation.last_verified <= today
        and citation.jurisdiction in jurisdictions
        and (citation.effective_date is None or citation.effective_date <= today)
        and citation.source_id == item.provision.source_id
        and citation.provision_id == item.provision.provision_id
    )


def _general(locale: Locale, key: str = "guidance", **values: str) -> RightsClaim:
    return RightsClaim(kind=ClaimKind.GENERAL_GUIDANCE, text=rights_text(locale, key, **values))


def _verified_claim(locale: Locale, item: RetrievedProvision, registry: SearchRegistry) -> RightsClaim:
    provision = item.provision
    summary = provision.summary_en if locale.key == "en" else None
    if isinstance(registry, LegalRegistry) and locale.key != "en":
        summary = registry.localized_summary(provision.provision_id, locale.key)

    lines = [f"{rights_text(locale, 'source_summary')} — {summary}"] if summary else []
    excerpt = f"{rights_text(locale, 'source_quote')} — {provision.text}"
    if provision.text and len("\n".join([*lines, excerpt])) <= 800:
        lines.append(excerpt)
    if not lines:
        return RightsClaim(
            kind=ClaimKind.GENERAL_GUIDANCE, text=rights_text(locale, "source_open"), citations=[item.citation]
        )
    return RightsClaim(kind=ClaimKind.VERIFIED_PROVISION, text="\n".join(lines), citations=[item.citation])


def _record_claims(locale: Locale, context: Mapping[str, object]) -> list[RightsClaim]:
    claims = []
    terms = context.get("terms")
    ledger = context.get("ledger_summary")
    if isinstance(terms, dict) and (rate := _positive_decimal(terms.get("rate_pkr"))) is not None:
        claims.append(RightsClaim(kind=ClaimKind.USER_TERM, text=rights_text(locale, "user_rate", rate=str(rate))))
    if (
        isinstance(ledger, dict)
        and ledger.get("basis") == "contractual"
        and ledger.get("status") == CalculationStatus.COMPLETE
    ):
        amount = _positive_decimal(ledger.get("outstanding_pkr"))
        start, end = ledger.get("period_start"), ledger.get("period_end")
        if amount is not None and isinstance(start, str) and isinstance(end, str):
            try:
                dates = {"start": date.fromisoformat(start).isoformat(), "end": date.fromisoformat(end).isoformat()}
            except ValueError:
                return claims
            claims.append(
                RightsClaim(
                    kind=ClaimKind.POTENTIAL_CONCERN,
                    text=rights_text(locale, "potential_shortfall", amount=str(amount), **dates),
                )
            )
    return claims


def _positive_decimal(value: object) -> Decimal | None:
    if not isinstance(value, (str, Decimal, int)) or isinstance(value, bool):
        return None
    try:
        amount = Decimal(value)
    except InvalidOperation:
        return None
    return amount if amount.is_finite() and 0 < amount < 10**14 else None


def question_date(question: str) -> tuple[bool, date | None]:
    """Recognize an explicit ISO date and date cues that still need clarification."""
    normalized = normalize_text(question)
    dates = set(_ISO_DATE.findall(normalized))
    other_date = _DATE_CONTEXT.search(_ISO_DATE.sub(" ", normalized)) is not None
    if len(dates) != 1 or other_date:
        return bool(dates) or other_date, None
    try:
        return True, date.fromisoformat(dates.pop())
    except ValueError:
        return True, None


async def answer_rights_question(
    llm: LLMClient | None,
    question: str,
    *,
    language: Language | Locale,
    jurisdiction: Jurisdiction | None,
    user_context: Mapping[str, object] | None,
    registry: SearchRegistry | None,
    ctx: ExecutionContext | None,
) -> RightsAnswer:
    locale = language if isinstance(language, Locale) else Locale(Language(language))
    registry = load_registry() if registry is None else registry
    mentioned = jurisdictions_in_question(question)
    same_job = not mentioned or mentioned == {jurisdiction}
    if mentioned:
        jurisdiction = next(iter(mentioned)) if len(mentioned) == 1 else None
    topic = resolve_legal_topic(question)
    scope = jurisdiction or Jurisdiction.FEDERAL
    jurisdictions = (scope,)
    if scope != Jurisdiction.FEDERAL and topic != LegalTopic.MINIMUM_WAGE:
        jurisdictions += (Jurisdiction.FEDERAL,)
    today = pakistan_today()
    dated, on_date = question_date(question)
    needs_date = dated and (on_date is None or on_date > today)
    day = on_date or today
    retrieved = []
    if topic is not None and not needs_date:
        retrieved = [
            item
            for item in registry.search(question, jurisdictions=jurisdictions, topics=(topic,), on_date=day, limit=5)
            if topic in item.provision.topics
            and _eligible(item, jurisdictions, today)
            and (item.citation.effective_date is None or item.citation.effective_date <= day)
        ][:5]
    disclaimer = rights_text(locale, "disclaimer")
    context = {
        key: val
        for key, val in (user_context or {}).items()
        if key in _CONTEXT_FIELDS and val is not None and same_job and day == today and not needs_date
    }
    relevant_record_claims = _record_claims(locale, context)
    if not retrieved:
        return RightsAnswer(
            language=locale.language,
            jurisdiction=jurisdiction,
            claims=[
                RightsClaim(kind=ClaimKind.MISSING_INFORMATION, text=render_copy(locale, "rights_date_needed"))
                if needs_date
                else (
                    _general(locale, "no_topic_source", topic=topic_text(locale, topic))
                    if topic is not None
                    else _general(locale, "no_source")
                ),
                *relevant_record_claims,
                _general(locale),
            ],
            disclaimer=disclaimer,
            model_calls=0,
        )

    calls = 0
    selected = retrieved
    guidance = _general(locale)
    if llm is not None:
        guidance_options = re.split(r"(?<=[.۔]) ", guidance.text)
        options = dict(
            tier=ModelTier.REASONING,
            system_instruction=_ANSWER_PROMPT.system_instruction,
            untrusted_input=_ANSWER_PROMPT.pack(
                locale.language,
                locale.script,
                question=question,
                worker_context=context,
                retrieved_provisions=[
                    {"text": item.provision.text, **item.citation.model_dump(mode="json")} for item in retrieved
                ],
                guidance_options=guidance_options,
            ),
            response_model=CandidateAnswer,
            max_output_tokens=2048,
        )
        before = ctx.snapshot()["model_calls"] if ctx is not None else 0
        try:
            async with asyncio.timeout(ctx.remaining_seconds() if ctx is not None else None):
                if isinstance(llm, GenAIClient):
                    output = await llm.generate_structured(**options, ctx=ctx, max_retries=0)
                else:
                    model = BudgetedModel(llm, ctx) if ctx is not None else llm
                    output = await model.generate_structured(**options)
            candidate = CandidateAnswer.model_validate(output.value.model_dump())
            by_id = {item.provision.provision_id: item for item in retrieved}
            selected = [by_id[key] for key in dict.fromkeys(candidate.provision_ids) if key in by_id] or retrieved
            if (
                candidate.guidance is not None
                and matches_reply_script(locale.key, candidate.guidance)
                and candidate.guidance in guidance_options
            ):
                guidance = RightsClaim(kind=ClaimKind.GENERAL_GUIDANCE, text=candidate.guidance)
        except (ModelError, ValidationError, AttributeError, TimeoutError, BudgetExceeded):
            # Provider payloads may contain the worker's question. Keep them out of logs and fall back to retrieval.
            pass
        calls = ctx.snapshot()["model_calls"] - before if ctx is not None else 1
    return RightsAnswer(
        language=locale.language,
        jurisdiction=jurisdiction,
        claims=[*(_verified_claim(locale, item, registry) for item in selected), *relevant_record_claims, guidance],
        disclaimer=disclaimer,
        model_calls=calls,
    )


def render_rights_answer(answer: RightsAnswer, locale: Locale, *, limit: int = 2000) -> str:
    """Render complete claims and canonical citation metadata within the agent's message limit."""
    shown: set[tuple[str, str | None]] = set()
    paragraphs = []
    remaining = limit - len(answer.disclaimer)
    for claim in answer.claims:
        lines = [claim.text]
        new: list[Citation] = []
        for citation in claim.citations:
            if (citation.source_id, citation.provision_id) in shown:
                continue
            new.append(citation)
            title = " ".join(filter(None, (citation.title, citation.section_ref)))
            details = rights_text(
                locale,
                "source_details",
                jurisdiction=jurisdiction_text(locale, citation.jurisdiction),
                date=citation.effective_date.isoformat()
                if citation.effective_date
                else rights_text(locale, "unknown_date"),
            )
            lines.append(f"{title}. {details}")
        paragraph = "\n".join(lines)
        if len(paragraph) + 2 > remaining:
            continue
        remaining -= len(paragraph) + 2
        paragraphs.append(paragraph)
        shown.update((citation.source_id, citation.provision_id) for citation in new)
    return "\n\n".join([*paragraphs, answer.disclaimer])
