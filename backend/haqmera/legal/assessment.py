"""Assess the worker's stated terms and diary without inferring missing work or wages."""

from calendar import monthrange
from collections import defaultdict
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256

from haqmera.automation.reminders import payday_on_or_after
from haqmera.contracts.versioning import content_hash
from haqmera.ledger.engine import (
    active_records,
    as_of,
    calendar_days,
    job_terms,
    job_wages,
    pay_period_start,
    resolve_terms,
)
from haqmera.ledger.receipts import reconcile_receipts
from haqmera.legal.jurisdiction import jurisdiction_for_province
from haqmera.legal.registry import LegalRegistry, WageSchedule, Workplace
from haqmera.schemas.assistant import EmploymentProfile, EmploymentType
from haqmera.schemas.diary import (
    CalculationStatus,
    DiaryRecord,
    EmploymentTerms,
    LedgerDay,
    LedgerResult,
    PayArrangement,
    PaymentType,
)
from haqmera.schemas.domain import WageEntry
from haqmera.schemas.rights import (
    AssessmentFact,
    Citation,
    Concern,
    ConcernBasis,
    EmploymentAssessment,
    LegalTopic,
    MinimumWage,
    Provenance,
    VerificationStatus,
)
from haqmera.tools.wage_calculator import round_money

_WORKPLACES: dict[str, Workplace] = {
    "factory worker": "factory",
    "factory": "factory",
    "فیکٹری مزدور": "factory",
    "shop worker": "shop",
    "shop employee": "shop",
    "دکان کا ملازم": "shop",
    "industrial establishment worker": "industrial",
    "commercial establishment worker": "commercial",
    "domestic worker": "domestic",
    "گھریلو ملازم": "domestic",
}


def _workplace(profile: EmploymentProfile | None) -> Workplace | None:
    if profile is None:
        return None
    if profile.employment_type == EmploymentType.DOMESTIC_WORK:
        return "domestic"
    return _WORKPLACES.get(" ".join((profile.occupation or "").casefold().split()))


def _params(**values: object) -> dict[str, str]:
    return {key: str(value) for key, value in values.items()}


def _add(
    assessment: EmploymentAssessment,
    key: str,
    topic: LegalTopic,
    *,
    basis: ConcernBasis = ConcernBasis.RECORD_GAP,
    ids: Iterable[str] = (),
    params: dict[str, str] | None = None,
    amount: Decimal | None = None,
    citation: Citation | None = None,
) -> None:
    if basis == ConcernBasis.LEGAL_REQUIREMENT and (
        citation is None or citation.verification_status != VerificationStatus.VERIFIED
    ):
        raise ValueError("legal concerns require a verified citation")
    if citation is not None and citation not in assessment.citations:
        assessment.citations.append(citation)
    assessment.concerns.append(
        Concern(
            concern_id=f"concern-{len(assessment.concerns) + 1}",
            basis=basis,
            topic=topic,
            message_key=key,
            params=params or {},
            amount_pkr=amount,
            record_ids=sorted(set(ids))[:200],
            citations=[citation] if citation else [],
        )
    )


def _minimum_for_terms(term: EmploymentTerms, schedule: WageSchedule, wage: MinimumWage) -> Decimal | None:
    hours = term.standard_hours_per_day
    if term.arrangement == PayArrangement.HOURLY:
        return wage.hourly_pkr
    if term.arrangement == PayArrangement.PIECE_RATE:
        return None
    if term.arrangement == PayArrangement.MONTHLY:
        if (
            schedule.monthly_days is not None
            and term.working_days_per_month == schedule.monthly_days
            and (schedule.daily_hours is None or hours == schedule.daily_hours)
        ):
            return wage.monthly_pkr
        return None
    if hours is None or schedule.daily_hours is None or hours > schedule.daily_hours:
        return None
    if term.arrangement == PayArrangement.DAILY:
        if hours == schedule.daily_hours and wage.daily_pkr is not None:
            return wage.daily_pkr
        return wage.hourly_pkr * hours if wage.hourly_pkr is not None else None
    if term.working_days_per_week is not None and wage.hourly_pkr is not None:
        return wage.hourly_pkr * hours * term.working_days_per_week
    return None


def _check_minimum(
    assessment: EmploymentAssessment,
    registry: LegalRegistry,
    workplace: Workplace | None,
    terms_by_day: dict[date, EmploymentTerms | None],
    worked: dict[date, LedgerDay],
) -> None:
    if assessment.jurisdiction is None:
        return
    batches: dict[tuple[str, str], tuple[EmploymentTerms, Decimal, Citation, list[date]]] = {}
    benchmark: MinimumWage | None = None
    for day, term in terms_by_day.items():
        if term is None:
            continue
        match = registry.wage_schedule(assessment.jurisdiction, day)
        if match is None:
            assessment.missing.append("verified_minimum_wage")
            continue
        schedule, wage = match
        if workplace is None or workplace not in schedule.workplaces:
            assessment.missing.append("minimum_wage_coverage")
            continue
        if schedule.requires_worker_category:
            assessment.missing.append("minimum_wage_coverage")
            benchmark = wage
            continue
        floor = _minimum_for_terms(term, schedule, wage)
        if floor is None:
            assessment.missing.append("comparable_pay_basis")
            continue
        if wage.citation not in assessment.citations:
            assessment.citations.append(wage.citation)
        if term.rate_pkr < round_money(floor):
            key = (term.terms_id, schedule.provision_id)
            if key not in batches:
                batches[key] = (term, round_money(floor), wage.citation, [])
            batches[key][3].append(day)
    if benchmark is not None:
        if benchmark.citation not in assessment.citations:
            assessment.citations.append(benchmark.citation)
        source = registry.get_source(benchmark.citation.source_id)
        facts = _params(
            published_minimum_wage_applies_to=benchmark.applies_to,
            published_minimum_wage_effective_from=benchmark.effective_from,
        )
        for unit in ("monthly", "daily", "hourly"):
            rate = getattr(benchmark, f"{unit}_pkr")
            if rate is not None:
                facts[f"published_minimum_wage_{unit}_pkr"] = str(rate)
        _record_facts(
            assessment,
            facts,
            Provenance.LEGALLY_SOURCED,
            (source.content_sha256 if source else None) or content_hash(benchmark.model_dump(mode="json")),
        )
    for term, floor, citation, dates in batches.values():
        _add(
            assessment,
            "potential_minimum_wage_gap",
            LegalTopic.MINIMUM_WAGE,
            basis=ConcernBasis.LEGAL_REQUIREMENT,
            ids=(record_id for day in dates if day in worked for record_id in worked[day].record_ids),
            params=_params(
                rate=term.rate_pkr, minimum=floor, start=min(dates), end=max(dates), pay_basis=term.arrangement
            ),
            amount=floor - term.rate_pkr,
            citation=citation,
        )


def _check_hours(
    assessment: EmploymentAssessment,
    registry: LegalRegistry,
    workplace: Workplace | None,
    terms_by_day: dict[date, EmploymentTerms | None],
    worked: dict[date, LedgerDay],
) -> None:
    jurisdiction = assessment.jurisdiction
    weeks: dict[tuple[str, date, Decimal], tuple[Citation, list[LedgerDay]]] = {}
    for day, row in worked.items():
        if row.hours is None:
            assessment.missing.append("recorded_hours")
            continue
        term = terms_by_day.get(day)
        if term and term.standard_hours_per_day and row.hours > term.standard_hours_per_day and not row.overtime_hours:
            _add(
                assessment, "overtime_record_gap", LegalTopic.OVERTIME, ids=row.record_ids[:5], params=_params(day=day)
            )
        if jurisdiction is None or workplace is None:
            continue

        rules = registry.employment_rules(jurisdiction, workplace, day)
        hour_rules = {
            kind: [(rule, cite) for rule, cite in rules if rule.kind == kind]
            for kind in ("daily_hours", "weekly_hours", "overtime_multiplier")
        }
        if all(len(hour_rules[kind]) != 1 for kind in ("daily_hours", "weekly_hours")):
            assessment.missing.append("verified_working_hours")
        daily = hour_rules["daily_hours"]
        weekly = hour_rules["weekly_hours"]
        if len(weekly) == 1:
            rule, citation = weekly[0]
            assert rule.week_start is not None
            first = day - timedelta(days=(day.weekday() - rule.week_start) % 7)
            key = (rule.provision_id, first, rule.value)
            if key not in weeks:
                weeks[key] = (citation, [])
            weeks[key][1].append(row)
        if len(daily) == 1:
            rule, citation = daily[0]
            if row.hours > rule.value:
                _add(
                    assessment,
                    "potential_daily_hours",
                    LegalTopic.WORKING_HOURS,
                    basis=ConcernBasis.LEGAL_REQUIREMENT,
                    ids=row.record_ids[:5],
                    params=_params(day=day, hours=row.hours, limit=rule.value),
                    citation=citation,
                )

        # A statutory overtime trigger can differ from a maximum working-time limit.
        overtime = hour_rules["overtime_multiplier"]
        if not row.overtime_hours:
            continue
        if len(overtime) != 1:
            assessment.missing.append("verified_overtime_rate")
            continue
        rule, citation = overtime[0]
        if rule.time_rate_only and (term is None or term.arrangement == PayArrangement.PIECE_RATE):
            continue
        if term is None or term.overtime_rule_source != "worker_contract" or term.overtime_multiplier is None:
            assessment.missing.append("agreed_overtime_rate")
        elif term.overtime_multiplier < rule.value:
            # Diary overtime can start at the contractual threshold and may not qualify under the law.
            # The rule may be used only when a separately reviewed statutory trigger was reached.
            if rule.daily_trigger_hours is None:
                assessment.missing.append("verified_overtime_trigger")
            elif row.hours > rule.daily_trigger_hours:
                _add(
                    assessment,
                    "potential_overtime_rate",
                    LegalTopic.OVERTIME,
                    basis=ConcernBasis.LEGAL_REQUIREMENT,
                    ids=row.record_ids[:5],
                    params=_params(day=day, rate=term.overtime_multiplier, minimum=rule.value),
                    citation=citation,
                )

    for (provision_id, first, limit), (citation, rows) in weeks.items():
        last = first + timedelta(days=6)
        hours = sum((row.hours for row in rows if row.hours is not None), Decimal(0))
        if hours <= limit:
            continue
        # Do not apply a weekly threshold across a change in the underlying law.
        if not all(
            any(
                rule.provision_id == provision_id and rule.value == limit
                for rule, _ in registry.employment_rules(jurisdiction, workplace, day)
            )
            for day in (first, last)
        ):
            continue
        _add(
            assessment,
            "potential_weekly_hours",
            LegalTopic.WORKING_HOURS,
            basis=ConcernBasis.LEGAL_REQUIREMENT,
            ids=(record_id for row in rows for record_id in row.record_ids),
            params=_params(start=first, end=last, hours=hours, limit=limit),
            citation=citation,
        )


def _overdue_cycle_payday(
    ledger: LedgerResult, terms_by_day: dict[date, EmploymentTerms | None], today: date
) -> date | None:
    if len(terms_by_day) != (ledger.period_end - ledger.period_start).days + 1:
        return None
    term = terms_by_day.get(ledger.period_start)
    if term is None or any(version != term for version in terms_by_day.values()):
        return None
    if term.arrangement not in {PayArrangement.WEEKLY, PayArrangement.MONTHLY}:
        return None
    start, end = ledger.period_start, ledger.period_end
    if start != pay_period_start(end, term.arrangement):
        return None
    if term.arrangement == PayArrangement.WEEKLY and end.weekday() != 6:
        return None
    if term.arrangement == PayArrangement.MONTHLY and end.day != monthrange(end.year, end.month)[1]:
        return None
    due = payday_on_or_after(term, end)
    return due if due and (today - due).days > term.grace_days else None


def _review_ledger(
    assessment: EmploymentAssessment,
    ledger: LedgerResult,
    today: date,
    terms_by_day: dict[date, EmploymentTerms | None],
) -> None:
    _record_facts(
        assessment,
        {"recorded_received_pkr": str(ledger.received_pkr)},
        Provenance.SYSTEM_CALCULATED,
        content_hash(ledger.model_dump(mode="json", exclude={"computed_at"})),
    )
    gaps = defaultdict(list)
    for finding in ledger.findings:
        gaps[finding.kind].extend(finding.record_ids)
    if gaps.get("possible_duplicate"):
        _add(assessment, "possible_duplicate_payment", LegalTopic.WAGE_PAYMENT, ids=gaps["possible_duplicate"])
    if gaps.get("payment_coverage"):
        _add(assessment, "payment_period_unknown", LegalTopic.WAGE_PAYMENT, ids=gaps["payment_coverage"])
    if ledger.status != CalculationStatus.COMPLETE:
        assessment.missing.append("complete_ledger")
    if ledger.unexplained_deductions_pkr > 0:
        _add(
            assessment,
            "deduction_details_missing",
            LegalTopic.DEDUCTIONS,
            ids=(record_id for row in ledger.days if row.deducted_pkr > 0 for record_id in row.record_ids),
            amount=ledger.unexplained_deductions_pkr,
        )
    if not ledger.outstanding_pkr or ledger.status != CalculationStatus.COMPLETE or assessment.period_end >= today:
        return
    if ledger.received_pkr <= 0:
        overdue = _overdue_cycle_payday(ledger, terms_by_day, today)
        _add(
            assessment,
            "overdue_payment_record_missing" if overdue else "payment_record_missing",
            LegalTopic.WAGE_PAYMENT,
            ids=ledger.record_ids,
            params=_params(due=overdue) if overdue else None,
        )
    elif not gaps:
        _add(
            assessment,
            "contractual_balance",
            LegalTopic.WAGE_PAYMENT,
            basis=ConcernBasis.CONTRACTUAL,
            ids=ledger.record_ids,
            amount=ledger.outstanding_pkr,
            params=_params(amount=ledger.outstanding_pkr),
        )


def _finish(assessment: EmploymentAssessment) -> EmploymentAssessment:
    assessment.missing = list(dict.fromkeys(assessment.missing))
    actions = []
    if assessment.missing:
        actions.append("review_missing_info")
    if any(c.basis != ConcernBasis.LEGAL_REQUIREMENT for c in assessment.concerns):
        actions.append("review_diary_records")
    if any(c.basis == ConcernBasis.LEGAL_REQUIREMENT for c in assessment.concerns):
        actions.append("review_cited_provisions")
    assessment.next_actions = actions
    snapshot = assessment.model_dump_json(exclude={"assessment_id"})
    assessment.assessment_id = sha256(snapshot.encode()).hexdigest()
    return assessment


def _record_facts(
    assessment: EmploymentAssessment, facts: dict[str, str], provenance: Provenance, revision: str
) -> None:
    assessment.facts.update(facts)
    assessment.sourced_facts.update(
        {
            key: AssessmentFact(value=value, provenance=provenance, source_revision=revision)
            for key, value in facts.items()
        }
    )


def assess_employment(
    user_id: str,
    employment_id: str | None,
    start: date,
    end: date,
    *,
    profile: EmploymentProfile | None,
    terms: Iterable[EmploymentTerms],
    ledger: LedgerResult | None,
    registry: LegalRegistry,
    today: date,
) -> EmploymentAssessment:
    if start > end or end > today or (end - start).days > 366:
        raise ValueError("invalid assessment period")
    if profile is not None and (profile.user_id, profile.employment_id) != (user_id, employment_id):
        profile = None
    if ledger is not None and (ledger.user_id, ledger.employment_id, ledger.period_start, ledger.period_end) != (
        user_id,
        employment_id,
        start,
        end,
    ):
        ledger = None
    scoped_terms = job_terms(terms, user_id, employment_id) if employment_id else []
    if profile and profile.start_date:
        days = calendar_days(max(start, profile.start_date), end)
    else:
        days = calendar_days(start, end)
    terms_by_day = {day: resolve_terms(scoped_terms, day) for day in days}
    jurisdiction = None
    if profile is not None:
        jurisdiction = jurisdiction_for_province(profile.province or profile.district)
    workplace = _workplace(profile)
    assessment = EmploymentAssessment(
        assessment_id="pending",
        user_id=user_id,
        employment_id=employment_id,
        period_start=start,
        period_end=end,
        jurisdiction=jurisdiction,
        created_at=as_of(today),
    )
    latest = next((term for term in reversed(terms_by_day.values()) if term is not None), None)
    if latest is not None:
        facts = _params(pay_arrangement=latest.arrangement, agreed_rate_pkr=latest.rate_pkr)
        if latest.standard_hours_per_day is not None:
            facts["agreed_hours_per_day"] = str(latest.standard_hours_per_day)
        revision = content_hash(latest.model_dump(mode="json", exclude={"created_at"}))
        _record_facts(assessment, facts, Provenance.USER_REPORTED, revision)
    if profile is not None and profile.employment_type is not None:
        _record_facts(
            assessment,
            {"employment_type": profile.employment_type.value},
            Provenance.USER_REPORTED,
            content_hash(profile.model_dump(mode="json", exclude={"created_at", "updated_at"})),
        )
    if not terms_by_day or any(term is None for term in terms_by_day.values()):
        assessment.missing.append("employment_terms")
    if jurisdiction is None:
        assessment.missing.append("work_jurisdiction")
    if workplace is None:
        assessment.missing.append("workplace_type")

    worked = (
        {row.work_date: row for row in ledger.days if row.worked and row.work_date in terms_by_day} if ledger else {}
    )
    _check_minimum(assessment, registry, workplace, terms_by_day, worked)
    _check_hours(assessment, registry, workplace, terms_by_day, worked)
    if ledger is None:
        assessment.missing.append("employment_ledger")
    else:
        _review_ledger(assessment, ledger, today, terms_by_day)
    if worked and not any(term and (term.payday_weekday or term.payday_day_of_month) for term in terms_by_day.values()):
        assessment.missing.append("agreed_payday")
    return _finish(assessment)


def assess_payment_timing(
    assessment: EmploymentAssessment,
    *,
    profile: EmploymentProfile | None,
    terms: Iterable[EmploymentTerms],
    records: Iterable[DiaryRecord],
    wage_entries: Iterable[WageEntry],
    registry: LegalRegistry,
    today: date,
) -> EmploymentAssessment:
    """Use dated, explicitly allocated receipts. The Phase 3 ledger aggregates them by earned date."""
    assessment = assessment.model_copy(deep=True)
    uid, job = assessment.user_id, assessment.employment_id
    if job is None:
        return assessment
    if profile is not None and (profile.user_id, profile.employment_id) != (uid, job):
        profile = None
    workplace = _workplace(profile)
    scoped_terms = job_terms(terms, uid, job)
    receipts, findings = reconcile_receipts(job_wages(wage_entries, uid, job), active_records(records, uid, job), today)
    review_ids = {record_id for finding in findings for record_id in finding.record_ids}
    late: dict[tuple[str, str | None], list[tuple[date, date, tuple[str, ...], Citation | None]]] = defaultdict(list)
    for receipt in receipts:
        row = receipt.diary
        if (
            row is None
            or row.payment_date is None
            or row.payment_type not in {PaymentType.SALARY, PaymentType.PARTIAL}
            or row.covers_from is None
            or row.covers_to is None
            or not assessment.period_start <= row.covers_from <= row.covers_to <= assessment.period_end
            or any(record_id in review_ids for record_id in receipt.record_ids)
        ):
            continue
        earned_end = row.covers_to
        term = resolve_terms(scoped_terms, earned_end)
        agreed_due = payday_on_or_after(term, earned_end) if term is not None else None
        if agreed_due and receipt.paid_on > agreed_due:
            late["contractual_payment_after_payday", None].append(
                (receipt.paid_on, agreed_due, receipt.record_ids, None)
            )
        if assessment.jurisdiction is None or workplace is None:
            continue
        rules = [
            (rule, citation)
            for rule, citation in registry.employment_rules(assessment.jurisdiction, workplace, earned_end)
            if rule.kind == "payment_days"
        ]
        if len(rules) != 1:
            assessment.missing.append("verified_payment_timing")
            continue
        rule, citation = rules[0]
        due = earned_end + timedelta(days=int(rule.value))
        if receipt.paid_on > due:
            at_payment = registry.employment_rules(assessment.jurisdiction, workplace, receipt.paid_on)
            if (rule, citation) in at_payment:
                late["potential_late_payment", citation.provision_id].append(
                    (receipt.paid_on, due, receipt.record_ids, citation)
                )
    for (key, _), examples in sorted(late.items()):
        paid, due, _, citation = max(examples, key=lambda example: (example[0] - example[1], example[0]))
        _add(
            assessment,
            key,
            LegalTopic.WAGE_PAYMENT,
            basis=ConcernBasis.LEGAL_REQUIREMENT if citation else ConcernBasis.CONTRACTUAL,
            ids=(record_id for _, _, ids, _ in examples for record_id in ids),
            params=_params(paid=paid, due=due, receipt_count=len(examples)),
            citation=citation,
        )
    return _finish(assessment)


def assess_complete_employment(
    user_id: str,
    employment_id: str | None,
    start: date,
    end: date,
    *,
    profile: EmploymentProfile | None,
    terms: Iterable[EmploymentTerms],
    ledger: LedgerResult | None,
    records: Iterable[DiaryRecord],
    wage_entries: Iterable[WageEntry],
    registry: LegalRegistry,
    today: date,
) -> EmploymentAssessment:
    terms = list(terms)
    assessment = assess_employment(
        user_id, employment_id, start, end, profile=profile, terms=terms, ledger=ledger, registry=registry, today=today
    )
    return assess_payment_timing(
        assessment,
        profile=profile,
        terms=terms,
        records=records,
        wage_entries=wage_entries,
        registry=registry,
        today=today,
    )
