"""Validated offline registry with date-scoped, jurisdiction-aware lexical retrieval."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal
from functools import lru_cache
from importlib.resources import files
from math import log
from typing import Literal

from pydantic import Field, model_validator

from haqmera.rights_copy import matches_reply_script
from haqmera.schemas.common import StrictModel, pakistan_today
from haqmera.schemas.rights import (
    Authority,
    Citation,
    Jurisdiction,
    LegalProvision,
    LegalSource,
    LegalTopic,
    MinimumWage,
    RetrievedProvision,
    SourceCategory,
    VerificationStatus,
)

_ALIASES = {
    LegalTopic.MINIMUM_WAGE: (
        "minimum wage",
        "minimum wages",
        "minimum pay",
        "minimum salary",
        "wage floor",
        "کم از کم اجرت",
        "کم از کم تنخواہ",
        "کم از کم مزدوری",
        "کم از کم دیہاڑی",
        "kam az kam ujrat",
        "kam az kam tankhwah",
        "kam az kam tankhwa",
        "kam az kam mazdoori",
        "kam se kam ujrat",
        "kam se kam dihari",
        "گھٹ توں گھٹ مزدوری",
        "گھٹ توں گھٹ دیہاڑی",
        "گھٹ توں گھٹ تنخواہ",
        "ghat ton ghat mazdoori",
    ),
    LegalTopic.OVERTIME: (
        "overtime",
        "over time",
        "extra hours",
        "اوور ٹائم",
        "اضافی گھنٹے",
        "زائد اوقات",
        "اضافی گھنٹوں",
        "ودھو گھنٹے",
        "ودھو گھنٹیاں",
        "ودھ گھنٹے",
        "اضافی کم",
        "wadhu ghante",
        "izafi ghante",
        "izafi ghanton",
        "zaid auqat",
    ),
    LegalTopic.WORKING_HOURS: (
        "working hours",
        "work hours",
        "shift",
        "کام کے اوقات",
        "کم دے گھنٹے",
        "kaam ke ghante",
        "kaam ke auqat",
    ),
    LegalTopic.HARASSMENT: ("harassment", "harasani", "harasgi", "ہراسانی", "ہراسگی", "ہراساں"),
    LegalTopic.WAGE_PAYMENT: (
        "payday",
        "unpaid wages",
        "wage payment",
        "pay day",
        "pay wages",
        "paying wages",
        "wages be paid",
        "wages",
        "wage",
        "paid",
        "salary",
        "تنخواہ",
        "اجرت",
        "دیہاڑی",
        "مزدوری",
        "پیسے کدوں",
        "ادائیگی",
        "tankhwah",
        "tankhwa",
        "tankhah",
        "ujrat",
        "dehari",
        "dihari",
        "mazdoori",
        "adaigi",
    ),
    LegalTopic.DEDUCTIONS: ("deduction", "deductions", "کٹوتی", "katoti"),
    LegalTopic.EMPLOYMENT_CONDITIONS: ("employment conditions", "conditions of work", "شرائط", "sharait"),
    LegalTopic.TERMINATION: ("dismissal", "termination", "برطرفی", "barkhast"),
    LegalTopic.HEALTH_SAFETY: ("safety", "unsafe", "injury", "حفاظت", "حادثہ", "hifazat"),
    LegalTopic.LEAVE: ("leave", "holiday", "چھٹی", "chutti", "chhutti"),
    LegalTopic.FORCED_LABOUR: (
        "forced labour",
        "forced labor",
        "bonded labour",
        "bonded labor",
        "جبری مشقت",
        "جبری مزدوری",
        "jabri mazdoori",
        "won't let me leave",
        "not allowed to leave",
        "جانے نہیں دیتے",
        "جان نئیں دیندے",
        "janay nahi detay",
    ),
    LegalTopic.CHILD_LABOUR: (
        "child labour",
        "child labor",
        "بچوں سے مزدوری",
        "بچیاں توں مزدوری",
        "bachon se mazdoori",
    ),
    LegalTopic.DOMESTIC_WORK: (
        "domestic work",
        "household worker",
        "گھریلو ملازم",
        "گھریلو کام",
        "گھریلو کم",
        "gharelu kam",
    ),
    LegalTopic.COMPLAINT_PROCEDURE: ("complaint", "ombudsperson", "شکایت", "شکایت درج", "shikayat"),
}
_HISTORICAL = {VerificationStatus.OUTDATED, VerificationStatus.SUPERSEDED}
_RATE_QUESTION_PHRASES = (
    "how much",
    "what is",
    "what are",
    "current minimum",
    "rate",
    "rates",
    "amount",
    "kya hai",
    "kitni",
    "kitna",
    "kinni",
    "کیا ہے",
    "کتنی",
    "کتنا",
    "شرح",
    "کنی",
    "کنا",
)

Workplace = Literal["domestic", "factory", "shop", "industrial", "commercial"]
RuleKind = Literal["daily_hours", "weekly_hours", "overtime_multiplier", "payment_days"]


def _tokens(value: str) -> list[str]:
    normalized = unicodedata.normalize("NFKC", value).casefold().translate(str.maketrans("يك", "یک"))
    normalized = "".join(char for char in normalized if not unicodedata.combining(char) and char != "ـ")
    return re.findall(r"[^\W_]+", normalized)


_TOPIC_PHRASES = {topic: tuple(" ".join(_tokens(alias)) for alias in aliases) for topic, aliases in _ALIASES.items()}
_CONTEXT_TOPICS = {LegalTopic.WAGE_PAYMENT, LegalTopic.COMPLAINT_PROCEDURE, LegalTopic.DOMESTIC_WORK}


def _topic_matches(words: list[str]) -> dict[LegalTopic, int]:
    phrase = f" {' '.join(words)} "
    return {
        topic: max(len(alias.split()) for alias in matches)
        for topic, aliases in _TOPIC_PHRASES.items()
        if (matches := [alias for alias in aliases if f" {alias} " in phrase])
    }


def _primary_topic(matches: dict[LegalTopic, int]) -> LegalTopic | None:
    # Minimum wage and overtime commonly also mention pay, and harassment commonly mentions complaints.
    return max(matches, key=lambda topic: (topic not in _CONTEXT_TOPICS, matches[topic]), default=None)


def resolve_legal_topic(question: str) -> LegalTopic | None:
    return _primary_topic(_topic_matches(_tokens(question)))


def _citation(source: LegalSource, provision: LegalProvision) -> Citation:
    return Citation(
        source_id=source.source_id,
        provision_id=provision.provision_id,
        title=source.title,
        section_ref=provision.section_ref,
        jurisdiction=source.jurisdiction,
        effective_date=source.effective_date,
        official_url=source.official_url,
        verification_status=source.verification_status,
        last_verified=source.last_verified,
    )


def _in_period(day: date, start: date | None, end: date | None) -> bool:
    return (start is None or start <= day) and (end is None or day <= end)


def _scope(jurisdiction: Jurisdiction | None) -> tuple[Jurisdiction, ...]:
    if jurisdiction is None or jurisdiction == Jurisdiction.FEDERAL:
        return (Jurisdiction.FEDERAL,)
    return (jurisdiction, Jurisdiction.FEDERAL)


class WageSchedule(StrictModel):
    """Machine-readable comparison scope checked independently of the published rate."""

    provision_id: str
    jurisdiction: Jurisdiction
    monthly_pkr: Decimal | None = None
    daily_pkr: Decimal | None = None
    hourly_pkr: Decimal | None = None
    applies_to: str
    effective_from: date
    effective_to: date | None = None
    workplaces: list[Workplace] = Field(min_length=1)
    monthly_days: int | None = Field(default=None, ge=1, le=31)
    daily_hours: Decimal | None = Field(default=None, gt=0, le=24)
    # A notice may be safe to show while age, grade or other eligibility facts are still missing.
    requires_worker_category: bool = True


class EmploymentRule(StrictModel):
    """A numerical rule for a reviewed workplace scope and one cited provision."""

    provision_id: str
    workplaces: list[Workplace] = Field(min_length=1)
    kind: RuleKind
    value: Decimal = Field(gt=0, le=168)
    daily_trigger_hours: Decimal | None = Field(default=None, gt=0, le=24)
    week_start: int | None = Field(default=None, ge=0, le=6)
    # Rules requiring another eligibility fact must wait for a contract that can represent it.
    time_rate_only: bool = False

    @model_validator(mode="after")
    def validate_rule(self) -> EmploymentRule:
        if (self.kind == "weekly_hours") != (self.week_start is not None):
            raise ValueError("weekly hours require an explicit week start")
        if self.daily_trigger_hours is not None and self.kind != "overtime_multiplier":
            raise ValueError("daily overtime trigger requires an overtime rate rule")
        if self.kind == "daily_hours" and self.value > 24:
            raise ValueError("daily hours cannot exceed 24")
        if self.kind == "payment_days" and self.value != self.value.to_integral_value():
            raise ValueError("payment days require a whole number of days")
        return self


class _LocalizedSummaries(StrictModel):
    ur: str = Field(min_length=1, max_length=600)
    ur_roman: str = Field(alias="ur-roman", min_length=1, max_length=600)
    pa: str = Field(min_length=1, max_length=600)


class _RegistryData(StrictModel):
    sources: list[LegalSource] = Field(default_factory=list)
    provisions: list[LegalProvision] = Field(default_factory=list)
    minimum_wages: list[WageSchedule] = Field(default_factory=list)
    authorities: list[Authority] = Field(default_factory=list)
    employment_rules: list[EmploymentRule] = Field(default_factory=list)
    reviewed_from: dict[str, date] = Field(default_factory=dict)
    reviewed_through: dict[str, date] = Field(default_factory=dict)
    provision_summaries: dict[str, _LocalizedSummaries] = Field(default_factory=dict)


def _index[T](items: Iterable[T], attribute: str) -> dict[str, T]:
    indexed = {}
    for item in items:
        key = getattr(item, attribute)
        if key in indexed:
            raise ValueError(f"duplicate {attribute}: {key}")
        indexed[key] = item
    return indexed


class LegalRegistry:
    def __init__(
        self,
        sources: Iterable[LegalSource] = (),
        provisions: Iterable[LegalProvision] = (),
        minimum_wages: Iterable[WageSchedule] = (),
        authorities: Iterable[Authority] = (),
        employment_rules: Iterable[EmploymentRule] = (),
        *,
        reviewed_from: Mapping[str, date] | None = None,
        reviewed_through: Mapping[str, date] | None = None,
        provision_summaries: Mapping[str, _LocalizedSummaries] | None = None,
    ) -> None:
        # Copy input and output models so a consumer cannot mutate the cached reference data.
        data = _RegistryData(
            sources=list(sources),
            provisions=list(provisions),
            minimum_wages=list(minimum_wages),
            authorities=list(authorities),
            employment_rules=list(employment_rules),
            reviewed_from=dict(reviewed_from or {}),
            reviewed_through=dict(reviewed_through or {}),
            provision_summaries=dict(provision_summaries or {}),
        ).model_copy(deep=True)
        self._sources = _index(data.sources, "source_id")
        self._authorities = _index(data.authorities, "authority_id")
        self._provisions = _index(data.provisions, "provision_id")
        self._summaries = {
            provision_id: summaries.model_dump(by_alias=True)
            for provision_id, summaries in data.provision_summaries.items()
        }
        if any(
            provision_id not in self._provisions
            or not all(matches_reply_script(locale, text) for locale, text in summaries.items())
            for provision_id, summaries in self._summaries.items()
        ):
            raise ValueError("localized summaries require a known provision and matching reply scripts")
        self._wages: list[tuple[WageSchedule, MinimumWage]] = []
        self._rules = data.employment_rules
        self._reviewed_from = data.reviewed_from
        self._reviewed_through = data.reviewed_through
        self._validate_reference_data(data)
        self._documents = {
            p.provision_id: Counter(_tokens(f"{p.heading} {p.heading} {p.text} {p.summary_en or ''}"))
            for p in self._provisions.values()
        }
        self._frequency = Counter(token for doc in self._documents.values() for token in doc)
        self._average_length = (
            sum(sum(doc.values()) for doc in self._documents.values()) / max(len(self._documents), 1) or 1
        )

    @classmethod
    def from_json(cls, raw: str | bytes) -> LegalRegistry:
        data = _RegistryData.model_validate_json(raw)
        return cls(
            data.sources,
            data.provisions,
            data.minimum_wages,
            data.authorities,
            data.employment_rules,
            reviewed_from=data.reviewed_from,
            reviewed_through=data.reviewed_through,
            provision_summaries=data.provision_summaries,
        )

    def localized_summary(self, provision_id: str, locale: str) -> str | None:
        return self._summaries.get(provision_id, {}).get(locale)

    def _validate_reference_data(self, data: _RegistryData) -> None:
        for bounds in (self._reviewed_from, self._reviewed_through):
            for source_id, day in bounds.items():
                source = self._sources.get(source_id)
                if source is None or not _in_period(day, source.effective_date, source.effective_to):
                    raise ValueError(f"invalid review date: {source_id}")
        provision_sources = {provision.source_id for provision in data.provisions}
        for source in data.sources:
            if source.effective_date and source.effective_to and source.effective_to < source.effective_date:
                raise ValueError(f"inverted effective period: {source.source_id}")
            if source.verification_status in _HISTORICAL:
                # A replacement notice can establish the old notice's end date without supplying its text or start.
                if source.effective_to is None or (
                    source.effective_date is None and source.source_id in provision_sources
                ):
                    raise ValueError(f"historical provisions need a bounded effective period: {source.source_id}")
            start = self._reviewed_from.get(source.source_id)
            end = self._reviewed_through.get(source.source_id)
            if start and end and start > end:
                raise ValueError(f"inverted review period: {source.source_id}")
        for provision in data.provisions:
            if provision.source_id not in self._sources:
                raise ValueError(f"missing source for {provision.provision_id}")
        for authority in data.authorities:
            if authority.verification_status == VerificationStatus.VERIFIED:
                if (
                    not authority.source_url
                    or not authority.last_verified
                    or not any(
                        source.verification_status == VerificationStatus.VERIFIED
                        and source.official_url == authority.source_url
                        and source.last_verified == authority.last_verified
                        and source.jurisdiction == authority.jurisdiction
                        and source.category == SourceCategory.AUTHORITY_PAGE
                        for source in data.sources
                    )
                ):
                    raise ValueError(f"verified authority needs a matching verified source: {authority.authority_id}")
            elif any(
                (
                    authority.phone,
                    authority.address,
                    authority.portal_url,
                    authority.submission_steps,
                    authority.required_documents,
                )
            ):
                raise ValueError(f"unverified authority has contact or procedure data: {authority.authority_id}")
        for schedule in data.minimum_wages:
            provision, source = self._linked(schedule.provision_id)
            if (
                source.category != SourceCategory.NOTIFICATION
                or source.jurisdiction != schedule.jurisdiction
                or LegalTopic.MINIMUM_WAGE not in provision.topics
                or not any(rate is not None for rate in (schedule.monthly_pkr, schedule.daily_pkr, schedule.hourly_pkr))
                or (schedule.effective_to is not None and schedule.effective_to < schedule.effective_from)
                or not _in_period(schedule.effective_from, source.effective_date, source.effective_to)
                or (
                    source.effective_to
                    and (schedule.effective_to is None or schedule.effective_to > source.effective_to)
                )
            ):
                raise ValueError(f"invalid minimum wage schedule: {schedule.provision_id}")
            wage = MinimumWage(
                **schedule.model_dump(
                    exclude={"provision_id", "workplaces", "monthly_days", "daily_hours", "requires_worker_category"}
                ),
                citation=_citation(source, provision),
            )
            self._wages.append((schedule, wage))
        rule_topics = {
            "daily_hours": LegalTopic.WORKING_HOURS,
            "weekly_hours": LegalTopic.WORKING_HOURS,
            "overtime_multiplier": LegalTopic.OVERTIME,
            "payment_days": LegalTopic.WAGE_PAYMENT,
        }
        for rule in self._rules:
            provision, source = self._linked(rule.provision_id)
            if (
                rule_topics[rule.kind] not in provision.topics
                or source.category not in {SourceCategory.STATUTE, SourceCategory.RULES, SourceCategory.NOTIFICATION}
                or source.effective_date is None
            ):
                raise ValueError(f"assessment rule needs a dated legal provision: {rule.provision_id}")

    def _linked(self, provision_id: str) -> tuple[LegalProvision, LegalSource]:
        provision = self._provisions.get(provision_id)
        if provision is None:
            raise ValueError(f"missing provision: {provision_id}")
        return provision, self._sources[provision.source_id]

    def _available_on(self, source: LegalSource, day: date) -> bool:
        return _in_period(day, source.effective_date, source.effective_to) and _in_period(
            day, self._reviewed_from.get(source.source_id), self._reviewed_through.get(source.source_id)
        )

    def sources(
        self, *, jurisdiction: Jurisdiction | None = None, include_unverified: bool = False
    ) -> list[LegalSource]:
        return [
            source.model_copy(deep=True)
            for source in sorted(self._sources.values(), key=lambda source: source.source_id)
            if (jurisdiction is None or source.jurisdiction == jurisdiction)
            and (include_unverified or source.verification_status != VerificationStatus.UNVERIFIED)
        ]

    def get_source(self, source_id: str) -> LegalSource | None:
        source = self._sources.get(source_id)
        return source.model_copy(deep=True) if source else None

    def _score(self, provision: LegalProvision, tokens: set[str], topic_matches: dict[LegalTopic, int]) -> float:
        doc = self._documents[provision.provision_id]
        length_ratio = sum(doc.values()) / self._average_length
        score = 0.0
        for token in sorted(tokens & doc.keys()):
            frequency = doc[token]
            idf = log(1 + (len(self._documents) - self._frequency[token] + 0.5) / (self._frequency[token] + 0.5))
            score += idf * frequency * 2.2 / (frequency + 1.2 * (0.25 + 0.75 * length_ratio))
        return score + 3 * max((topic_matches.get(topic, 0) for topic in provision.topics), default=0)

    def search(
        self,
        query: str,
        *,
        jurisdictions: Iterable[Jurisdiction],
        topics: Iterable[LegalTopic] | None = None,
        on_date: date | None = None,
        limit: int = 5,
    ) -> list[RetrievedProvision]:
        allowed = list(dict.fromkeys((*jurisdictions, Jurisdiction.FEDERAL)))
        allowed.sort(key=lambda jurisdiction: jurisdiction == Jurisdiction.FEDERAL)
        day = on_date or pakistan_today()
        words = _tokens(query)
        tokens = set(words)
        topic_matches = _topic_matches(words)
        primary = _primary_topic(topic_matches)
        topic_filter = ({primary} if primary else None) if topics is None else set(topics)
        rate = None
        if primary == LegalTopic.MINIMUM_WAGE and topic_filter == {LegalTopic.MINIMUM_WAGE} and len(allowed) == 2:
            rate = self.minimum_wage(allowed[0], day)
        phrase = f" {' '.join(words)} "
        rate_question = (
            rate is not None
            and topic_matches.keys() <= {LegalTopic.MINIMUM_WAGE, LegalTopic.WAGE_PAYMENT}
            and any(f" {cue} " in phrase for cue in _RATE_QUESTION_PHRASES)
        )
        ranked = []
        for provision in self._provisions.values():
            source = self._sources[provision.source_id]
            if source.jurisdiction not in allowed or not self._available_on(source, day):
                continue
            status = source.verification_status
            if status == VerificationStatus.UNVERIFIED or (status in _HISTORICAL and on_date is None):
                continue
            if topic_filter is not None and not topic_filter.intersection(provision.topics):
                continue
            published_rate = rate is not None and provision.provision_id == rate.citation.provision_id
            if rate_question and not published_rate:
                continue
            score = self._score(provision, tokens, topic_matches)
            if score > 0 or (not tokens and topic_filter):
                ranked.append((allowed.index(source.jurisdiction), not published_rate, -score, provision.provision_id))
        ranked.sort()
        return [
            RetrievedProvision(
                provision=self._provisions[provision_id].model_copy(deep=True),
                citation=_citation(
                    self._sources[self._provisions[provision_id].source_id], self._provisions[provision_id]
                ),
                score=-score,
            )
            for _, _, score, provision_id in ranked[: max(0, limit)]
        ]

    def minimum_wage(self, jurisdiction: Jurisdiction, on_date: date) -> MinimumWage | None:
        match = self.wage_schedule(jurisdiction, on_date)
        return match[1] if match else None

    def wage_schedule(self, jurisdiction: Jurisdiction, on_date: date) -> tuple[WageSchedule, MinimumWage] | None:
        # A federal schedule may be ICT-specific. Never substitute a different jurisdiction's rate.
        candidates = [
            (schedule, wage)
            for schedule, wage in self._wages
            if wage.jurisdiction == jurisdiction
            and wage.citation.verification_status == VerificationStatus.VERIFIED
            and self._available_on(self._sources[wage.citation.source_id], on_date)
            and _in_period(on_date, wage.effective_from, wage.effective_to)
        ]
        if not candidates:
            return None
        latest = max(wage.effective_from for _, wage in candidates)
        selected = [(schedule, wage) for schedule, wage in candidates if wage.effective_from == latest]
        if len(selected) != 1:
            return None  # A jurisdiction-only lookup cannot resolve competing classifications.
        schedule, wage = selected[0]
        return schedule.model_copy(deep=True), wage.model_copy(deep=True)

    def employment_rules(
        self, jurisdiction: Jurisdiction, workplace: Workplace, on_date: date
    ) -> list[tuple[EmploymentRule, Citation]]:
        matches = []
        for rule in self._rules:
            provision, source = self._linked(rule.provision_id)
            if (
                workplace in rule.workplaces
                and source.jurisdiction == jurisdiction
                and source.verification_status == VerificationStatus.VERIFIED
                and self._available_on(source, on_date)
            ):
                matches.append((rule.model_copy(deep=True), _citation(source, provision)))
        return matches

    def authorities(
        self,
        *,
        jurisdiction: Jurisdiction | None = None,
        topic: LegalTopic | None = None,
        verified_only: bool = True,
    ) -> list[Authority]:
        allowed = _scope(jurisdiction) if jurisdiction is not None else tuple(Jurisdiction)
        return [
            authority.model_copy(deep=True)
            for authority in sorted(
                self._authorities.values(),
                key=lambda authority: (
                    authority.jurisdiction != jurisdiction,
                    not authority.emergency,
                    authority.authority_id,
                ),
            )
            if authority.jurisdiction in allowed
            and (topic is None or topic in authority.topics)
            and (not verified_only or authority.verification_status == VerificationStatus.VERIFIED)
        ]

    def get_authority(self, authority_id: str) -> Authority | None:
        authority = self._authorities.get(authority_id)
        return authority.model_copy(deep=True) if authority else None


@lru_cache(maxsize=1)
def load_registry() -> LegalRegistry:
    return LegalRegistry.from_json(files("haqmera.legal").joinpath("data", "registry.json").read_bytes())
