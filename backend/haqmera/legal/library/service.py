"""Read-only legal search with deterministic quotations, summaries and fallback."""

import asyncio
from collections.abc import Callable
from contextlib import suppress
from datetime import date
from decimal import Decimal
from typing import Literal, Protocol

import httpx
from pydantic import Field, StrictStr

from haqmera.core.interfaces import ExecutionContext
from haqmera.core.routing import emergency, worker_coercion
from haqmera.legal.library.config import SEARCH_COST_USD, LegalLibrarySettings, library_settings
from haqmera.legal.library.corpus import Corpus, Passage, load_corpus
from haqmera.legal.library.discovery import DiscoverySearch, SearchUnavailable
from haqmera.legal.library.query import SearchPlan, make_plan, tokens
from haqmera.legal.library.sources import CODE, CODE_STATUS
from haqmera.legal.library.summary import LibraryLanguage, SummaryClaim, grounded_summary
from haqmera.legal.registry import LegalRegistry, load_registry, resolve_legal_topic
from haqmera.runtime.errors import BudgetExceeded, DeadlineExceeded
from haqmera.schemas.common import StrictModel, pakistan_today
from haqmera.schemas.rights import Jurisdiction, VerificationStatus

Status = Literal["found", "no_result", "clarify_query", "safety_referral", "unavailable"]
Retrieval = Literal["vertex_search", "registry_fallback", "local_archive", "none"]
ProviderResult = Literal["ok", "no_match", "unavailable", "disabled", "budget", "not_attempted"]


class LibrarySearchRequest(StrictModel):
    query: StrictStr = Field(min_length=3, max_length=600)
    language: LibraryLanguage | None = None
    include_summary: bool = True


class LibrarySearchResult(StrictModel):
    language: LibraryLanguage
    status: Status
    retrieval: Retrieval = "none"
    provider: ProviderResult = "not_attempted"
    passages: list[Passage] = Field(default_factory=list)
    summary: list[SummaryClaim] = Field(default_factory=list)
    estimated_search_usd: Decimal = Decimal(0)
    message: str | None = None


class SearchBackend(Protocol):
    async def search(self, terms: str) -> dict: ...


_MESSAGES = {
    "clarify_query": {
        "en": "Try a labour-law topic or name the Act and section.",
        "ur": "مزدوری کے قانون کا موضوع یا قانون کا نام اور دفعہ بتائیں۔",
        "ur-roman": "Mazdoori ke qanoon ka mauzoo ya qanoon ka naam aur dafa batayen.",
        "pa": "مزدوری دے قانون دا موضوع یا قانون دا ناں تے دفعہ دسو۔",
    },
    "no_result": {
        "en": "No matching verified passage was found in the Punjab legal library.",
        "ur": "پنجاب کے قانونی ذخیرے میں اس سوال سے متعلق کوئی تصدیق شدہ اقتباس نہیں ملا۔",
        "ur-roman": "Punjab ke qanooni zakhire mein is sawal se mutalliq koi tasdeeq shuda iqtibas nahi mila.",
        "pa": "پنجاب دے قانونی ذخیرے وچ ایس سوال بارے کوئی تصدیق شدہ اقتباس نئیں لبھیا۔",
    },
    "safety_referral": {
        "en": "For urgent help, open the HaqMera safety assistant.",
        "ur": "فوری مدد کے لیے حق میرا میں حفاظت کی رہنمائی کھولیں۔",
        "ur-roman": "Fori madad ke liye HaqMera mein hifazat ki rehnumai kholen.",
        "pa": "فوری مدد لئی حق میرا وچ حفاظت دی راہنمائی کھولو۔",
    },
    "unavailable": {
        "en": "Search is temporarily unavailable. No matching passage was found in the offline registry.",
        "ur": "تلاش ابھی دستیاب نہیں۔ آف لائن رجسٹری میں متعلقہ اقتباس نہیں ملا۔",
        "ur-roman": "Talash abhi dastiyab nahi. Offline registry mein mutalliq iqtibas nahi mila.",
        "pa": "تلاش ہن دستیاب نئیں۔ آف لائن رجسٹری وچ متعلقہ اقتباس نئیں لبھیا۔",
    },
}

_ARCHIVE_LABELS = {
    "en": CODE_STATUS,
    "ur": "قانون منظور ہو چکا ہے۔ اس کے نافذ ہونے کی تصدیق باقی ہے۔ یہ عبارت یہاں لاگو نہیں کی گئی۔",
    "ur-roman": "Qanoon manzoor ho chuka hai. Is ke nafiz hone ki tasdeeq baqi hai. "
    "Yeh ibarat yahan lagu nahi ki gayi.",
    "pa": "قانون منظور ہو گیا اے۔ ایہدے لاگو ہون دی تصدیق باقی اے۔ ایہہ لکھت اتھے لاگو نئیں کیتی گئی۔",
}


def _registry_passages(
    registry: LegalRegistry, corpus: Corpus, plan: SearchPlan, query: str, limit: int
) -> list[Passage]:
    # Search the existing registry for provision identities, then hydrate from the same pinned corpus as cloud hits.
    topic = resolve_legal_topic(query) or resolve_legal_topic(plan.query)
    rows = registry.search(
        plan.query,
        jurisdictions=(Jurisdiction.PUNJAB,),
        topics=(topic,) if topic and not plan.section else None,
        on_date=date(plan.year, 12, 31) if plan.year is not None and plan.year < pakistan_today().year else None,
        limit=100,
    )
    scores = {}
    for rank, row in enumerate(rows):
        source_id = row.citation.source_id
        if (
            row.citation.verification_status != VerificationStatus.VERIFIED
            or source_id == CODE
            or source_id not in corpus.blocks
        ):
            continue
        section = row.citation.section_ref.rstrip(".")
        for index, block in enumerate(corpus.blocks[source_id]):
            if not corpus.eligible(block, plan) or (section != "(a)" and section != block.section):
                continue
            focus = len(plan.focus & corpus.words[source_id][index])
            if not (plan.targets or plan.section or focus):
                continue
            passage_words = f" {' '.join(tokens(block.text))} "
            registry_excerpt = f" {' '.join(tokens(row.provision.text))} "
            score = (registry_excerpt in passage_words, focus, -rank, -index)
            key = (source_id, index)
            scores[key] = max(scores.get(key, score), score)
    return corpus.top_passages(scores, limit)


def _archival_passages(corpus: Corpus, plan: SearchPlan, limit: int) -> list[Passage]:
    """An explicit Code lookup can show archival text while cloud indexing catches up."""
    scores = {}
    for index, block in enumerate(corpus.blocks[CODE]):
        if not corpus.eligible(block, plan):
            continue
        rank = next(
            (
                i
                for i, (source, section, sub) in enumerate(plan.targets)
                if (source, section) == block.address[:2] and (not sub or sub == block.subsection)
            ),
            len(plan.targets),
        )
        scores[(CODE, index)] = (-rank, -index)
    return corpus.top_passages(scores, limit)


class LegalLibrary:
    def __init__(
        self,
        settings: LegalLibrarySettings,
        backend: SearchBackend | None = None,
        *,
        registry: LegalRegistry | None = None,
        corpus: Corpus | None = None,
    ):
        self.settings = settings
        self.backend = backend
        self.registry = registry
        self.corpus = corpus

    async def search(
        self,
        request: LibrarySearchRequest,
        *,
        ctx: ExecutionContext | None = None,
        spend_limit: Decimal | None = None,
        fallback: bool = True,
        charge_tool: Callable[[str], None] | None = None,
    ) -> LibrarySearchResult:
        language = request.language or self.settings.language
        if emergency(request.query) or worker_coercion(request.query):
            return self._empty(language, "safety_referral", "not_attempted")
        plan = make_plan(request.query)
        if plan is None:
            return self._empty(language, "clarify_query", "not_attempted")
        corpus = self.corpus or load_corpus()
        provider: ProviderResult = "disabled"
        cost = Decimal(0)
        if self.settings.enabled:
            cap = self.settings.cost_cap_usd if spend_limit is None else min(self.settings.cost_cap_usd, spend_limit)
            budget = None
            if ctx:
                # Exclude unknown/in-flight model spend when sharing a runtime budget.
                budget = getattr(ctx, "budget", None)
                existing = ctx.snapshot().get("est_cost_usd")
                if budget is None or existing is None:
                    cap = Decimal(0)
                else:
                    cap = min(cap, Decimal(str(budget.cost_limit_usd)) - Decimal(str(existing)))
            timeout = (
                min(self.settings.timeout_seconds, ctx.remaining_seconds()) if ctx else self.settings.timeout_seconds
            )
            if cap < SEARCH_COST_USD or timeout <= 0:
                provider = "budget"
            else:
                # Reduce the remaining model allotment before any cancellable I/O. The actual
                # model-use counters retain their existing meaning.
                if budget is not None:
                    budget.cost_limit_usd = float(Decimal(str(budget.cost_limit_usd)) - SEARCH_COST_USD)
                charge = charge_tool or (ctx.charge_tool if ctx else None)
                provider, cost, passages = await self._retrieve(plan, corpus, timeout, charge)
                if budget is not None and not cost:
                    budget.cost_limit_usd = float(Decimal(str(budget.cost_limit_usd)) + SEARCH_COST_USD)
                if passages:
                    return self._found(language, request, "vertex_search", provider, cost, passages)

        if fallback:
            passages = _registry_passages(
                self.registry or load_registry(), corpus, plan, request.query, self.settings.max_passages
            )
            if passages:
                return self._found(language, request, "registry_fallback", provider, cost, passages)
            if plan.source_id == CODE and (plan.section or plan.targets):
                passages = _archival_passages(corpus, plan, self.settings.max_passages)
                if passages:
                    return self._found(language, request, "local_archive", provider, cost, passages)
        status = "unavailable" if provider in {"disabled", "budget", "unavailable"} else "no_result"
        return self._empty(language, status, provider, cost)

    async def _retrieve(
        self, plan: SearchPlan, corpus: Corpus, seconds: float, charge_tool: Callable[[str], None] | None
    ) -> tuple[ProviderResult, Decimal, list[Passage]]:
        if charge_tool:
            try:
                charge_tool("search_legal_library")
            except (BudgetExceeded, DeadlineExceeded):
                return "budget", Decimal(0), []
        try:
            async with asyncio.timeout(seconds):
                if self.backend:
                    response = await self.backend.search(plan.query)
                else:
                    async with httpx.AsyncClient(timeout=seconds, follow_redirects=False) as client:
                        response = await DiscoverySearch(client, self.settings.search_url).search(plan.query)
        except SearchUnavailable as exc:
            return "unavailable", SEARCH_COST_USD if exc.attempted else Decimal(0), []
        except TimeoutError:
            return "unavailable", SEARCH_COST_USD, []
        passages = corpus.match(response, plan, self.settings)
        return ("ok" if passages else "no_match"), SEARCH_COST_USD, passages

    @staticmethod
    def _empty(
        language: LibraryLanguage, status: Status, provider: ProviderResult, cost: Decimal = Decimal(0)
    ) -> LibrarySearchResult:
        return LibrarySearchResult(
            language=language,
            status=status,
            provider=provider,
            estimated_search_usd=cost,
            message=_MESSAGES[status][language],
        )

    @staticmethod
    def _found(
        language: LibraryLanguage,
        request: LibrarySearchRequest,
        method: Retrieval,
        provider: ProviderResult,
        cost: Decimal,
        passages: list[Passage],
    ) -> LibrarySearchResult:
        return LibrarySearchResult(
            language=language,
            status="found",
            retrieval=method,
            provider=provider,
            estimated_search_usd=cost,
            passages=[
                passage.model_copy(update={"applicability_label": _ARCHIVE_LABELS[language]})
                if passage.applicability
                else passage
                for passage in passages
            ],
            summary=grounded_summary(passages, language) if request.include_summary else [],
        )


async def search_for_rights_agent(
    question: str,
    *,
    language: LibraryLanguage,
    jurisdiction: Jurisdiction | None,
    ctx: ExecutionContext | None,
    charge_tool: Callable[[str], None],
) -> LibrarySearchResult | None:
    """Call after the registry has no verified claim. Attach results as library excerpts."""
    settings = library_settings()
    if not settings.enabled or ctx is None or jurisdiction not in (None, Jurisdiction.PUNJAB):
        return None
    with suppress(ValueError):
        request = LibrarySearchRequest(query=question, language=language)
        result = await LegalLibrary(settings).search(request, ctx=ctx, fallback=False, charge_tool=charge_tool)
        if result.passages:
            return result
    return None


_AGENT_MESSAGE = {
    "en": "Open the cited passages from the Punjab legal library for the official wording.",
    "ur": "سرکاری عبارت کے لیے پنجاب کے قانونی ذخیرے کے حوالہ شدہ اقتباسات دیکھیں۔",
    "ur-roman": "Sarkari alfaaz ke liye Punjab ke qanooni zakhire ke hawala shuda iqtibas dekhein.",
    "pa": "سرکاری لکھت لئی پنجاب دے قانونی ذخیرے وچ دتے حوالے ویکھو۔",
}


def render_library_message(result: LibrarySearchResult) -> str:
    if result.summary:
        return result.summary[0].text
    message = _AGENT_MESSAGE[result.language]
    if result.passages and result.passages[0].applicability:
        return f"{message} {result.passages[0].applicability_label or _ARCHIVE_LABELS[result.language]}"
    return message
