from datetime import date, timedelta
from decimal import Decimal

import pytest

from haqmera.core.localization import LOCALE_KEYS
from haqmera.legal.assessment import assess_employment, assess_payment_timing
from haqmera.legal.copy import render_copy
from haqmera.legal.registry import LegalRegistry, load_registry
from haqmera.schemas.assistant import EmploymentProfile, EmploymentType, Province
from haqmera.schemas.diary import (
    CalculationStatus,
    DiaryRecord,
    EmploymentTerms,
    LedgerDay,
    LedgerFinding,
    LedgerResult,
    PayArrangement,
    PaymentType,
    RecordKind,
    RecordStatus,
)
from haqmera.schemas.rights import ConcernBasis, Jurisdiction, LegalTopic, SourceCategory

from .conftest import JOB, OWNER, START, TODAY, provision, schedule, source

DAY = date(2026, 8, 3)


def job(**changes):
    return EmploymentProfile.model_validate(
        {
            "user_id": OWNER,
            "employment_id": JOB,
            "province": Province.PUNJAB,
            "occupation": "factory worker",
        }
        | changes
    )


def term(**changes):
    return EmploymentTerms.model_validate(
        {
            "terms_id": "terms-first",
            "user_id": OWNER,
            "employment_id": JOB,
            "effective_from": START,
            "arrangement": PayArrangement.DAILY,
            "rate_pkr": "250",
            "standard_hours_per_day": "8",
            "working_days_per_month": 20,
            "working_days_per_week": 5,
        }
        | changes
    )


def _ledger(start=DAY, end=DAY, **changes):
    return LedgerResult.model_validate(
        {
            "user_id": OWNER,
            "employment_id": JOB,
            "period_start": start,
            "period_end": end,
            "status": CalculationStatus.COMPLETE,
            "record_ids": ["receipt-1", "attendance-1"],
            "days": [LedgerDay(work_date=start, worked=True, hours=Decimal(8), record_ids=["attendance-1"])],
        }
        | changes
    )


def _assess(catalog, *, profile=None, terms=None, ledger=None, start=DAY, end=DAY):
    return assess_employment(
        OWNER,
        JOB,
        start,
        end,
        profile=profile or job(),
        terms=[term()] if terms is None else terms,
        ledger=ledger or _ledger(start, end),
        registry=catalog,
        today=TODAY,
    )


def _concerns(assessment):
    return {item.message_key: item for item in assessment.concerns}


@pytest.mark.parametrize(
    ("arrangement", "rate", "minimum", "overrides"),
    [
        ("daily", "700", "800", {}),
        ("daily", "350", "400", {"standard_hours_per_day": "4"}),
        ("hourly", "95", "100", {"standard_hours_per_day": None}),
        ("weekly", "3950", "4000", {}),
        ("monthly", "15000", "16000", {}),
    ],
)
def test_unambiguous_minimum_wage_comparisons(arrangement, rate, minimum, overrides, registry):
    assessment = _assess(registry, terms=[term(arrangement=arrangement, rate_pkr=rate, **overrides)])
    concern = _concerns(assessment)["potential_minimum_wage_gap"]
    assert concern.basis == ConcernBasis.LEGAL_REQUIREMENT
    assert concern.amount_pkr == Decimal(minimum) - Decimal(rate)
    assert concern.params["pay_basis"] == arrangement
    assert concern.record_ids == ["attendance-1"]
    assert concern.citations == assessment.citations
    assert concern.citations[0].provision_id == "fake-wage-rate"
    assert assessment.model_calls == 0


@pytest.mark.parametrize(
    ("arrangement", "overrides"),
    [
        ("daily", {"standard_hours_per_day": None}),
        ("daily", {"standard_hours_per_day": "10"}),
        ("weekly", {"working_days_per_week": None}),
        ("weekly", {"standard_hours_per_day": None}),
        ("monthly", {"working_days_per_month": None}),
        ("monthly", {"working_days_per_month": 30}),
        ("monthly", {"standard_hours_per_day": "4"}),
        ("piece_rate", {}),
    ],
)
def test_ambiguous_minimum_comparisons_only_report_missing_info(arrangement, overrides, registry):
    assessment = _assess(registry, terms=[term(arrangement=arrangement, **overrides)])
    assert "potential_minimum_wage_gap" not in _concerns(assessment)
    assert "comparable_pay_basis" in assessment.missing


@pytest.mark.parametrize(
    "profile",
    [
        job(employment_type=EmploymentType.DOMESTIC_WORK),
        job(occupation="cook"),
        job(occupation="seller at market"),
    ],
)
def test_wage_notice_does_not_transfer_between_workplaces(profile, registry):
    assessment = _assess(registry, profile=profile)
    assert "potential_minimum_wage_gap" not in _concerns(assessment)
    assert "minimum_wage_coverage" in assessment.missing


def test_unverified_or_wrong_province_is_missing(registry):
    for assessment in (
        _assess(LegalRegistry()),
        _assess(registry, profile=job(province=Province.SINDH)),
    ):
        assert "verified_minimum_wage" in assessment.missing
        assert not assessment.citations


def test_verified_notice_can_be_browsed_when_worker_eligibility_is_unknown():
    notice = source(category=SourceCategory.NOTIFICATION)
    text = provision(notice, topic=LegalTopic.MINIMUM_WAGE)
    catalog = LegalRegistry([notice], [text], [schedule(text, requires_worker_category=True)])
    assert catalog.minimum_wage(Jurisdiction.PUNJAB, DAY) is not None
    result = _assess(catalog)
    assert "minimum_wage_coverage" in result.missing
    assert "potential_minimum_wage_gap" not in _concerns(result)


def test_exact_threshold_cites_without_concern(registry):
    item = _assess(registry, terms=[term(rate_pkr="800")])
    assert "potential_minimum_wage_gap" not in _concerns(item)
    assert item.citations[0].provision_id == "fake-wage-rate"


def test_term_versions_resolve_by_day(registry):
    end = DAY + timedelta(days=1)
    first = term(rate_pkr="700", effective_to=end)
    second = term(terms_id="second-term", rate_pkr="900", effective_from=end)
    assessment = _assess(registry, terms=[first, second], end=end)
    concern = _concerns(assessment)["potential_minimum_wage_gap"]
    assert concern.params["start"] == concern.params["end"] == DAY.isoformat()
    assert assessment.facts["agreed_rate_pkr"] == "900"


def test_foreign_inputs_are_discarded(registry):
    assessment = _assess(
        registry,
        profile=job(user_id="other-user"),
        terms=[term(user_id="other-user")],
        ledger=_ledger(user_id="other-user"),
    )
    assert not assessment.facts and not assessment.citations
    assert {"employment_ledger", "employment_terms", "work_jurisdiction"}.issubset(assessment.missing)
    assert assessment.user_id == OWNER


@pytest.mark.parametrize(
    ("profile", "provision_id"),
    [
        (job(), "fake-factory-hours"),
        (job(occupation="shop worker"), "fake-shop-hours"),
        (job(employment_type=EmploymentType.DOMESTIC_WORK), "fake-domestic-hours"),
        (job(occupation="seamstress"), None),
    ],
)
def test_hours_follow_workplace_source(profile, provision_id, registry):
    ledger = _ledger(days=[LedgerDay(work_date=DAY, worked=True, hours=Decimal(11), record_ids=["attendance-1"])])
    assessment = _assess(registry, profile=profile, ledger=ledger)
    concern = _concerns(assessment).get("potential_daily_hours")
    assert (concern.citations[0].provision_id if concern else None) == provision_id
    assert "overtime_record_gap" in _concerns(assessment) or provision_id is None


def test_production_historical_domestic_hours_cites_fetched_act():
    day = date(2025, 12, 1)
    ledger = _ledger(day, day, days=[LedgerDay(work_date=day, worked=True, hours=Decimal(9))])
    assessment = _assess(
        load_registry(),
        profile=job(employment_type=EmploymentType.DOMESTIC_WORK),
        terms=[term(effective_from=day)],
        ledger=ledger,
        start=day,
        end=day,
    )
    source = _concerns(assessment)["potential_daily_hours"].citations[0]
    assert source.source_id == "pb-domestic-workers-2019" and source.section_ref == "5."


def test_weekly_hours_sum_recorded_hours_with_verified_week_boundary(registry):
    end = DAY + timedelta(days=6)
    rows = [
        LedgerDay(work_date=DAY + timedelta(days=n), worked=True, hours=Decimal(8), record_ids=[str(n)])
        for n in range(6)
    ]
    concern = _concerns(_assess(registry, ledger=_ledger(DAY, end, days=rows), end=end))["potential_weekly_hours"]
    assert concern.params["hours"] == "48"
    assert concern.params["start"] == DAY.isoformat()
    assert len(concern.record_ids) == 6


@pytest.mark.parametrize(
    ("hours", "arrangement", "detected"),
    [
        (Decimal(11), "daily", True),
        (Decimal(9), "daily", False),
        (Decimal(11), "piece_rate", False),
    ],
)
def test_overtime_rate_needs_a_verified_trigger_and_eligible_arrangement(hours, arrangement, detected, registry):
    row = LedgerDay(work_date=DAY, worked=True, hours=hours, overtime_hours=Decimal(2))
    terms = term(arrangement=arrangement, overtime_multiplier="1.5", overtime_rule_source="worker_contract")
    assessment = _assess(registry, terms=[terms], ledger=_ledger(days=[row]))
    assert ("potential_overtime_rate" in _concerns(assessment)) == detected


def test_unknown_actual_hours_are_not_substituted_from_terms(registry):
    ledger = _ledger(days=[LedgerDay(work_date=DAY, worked=True)])
    result = _assess(registry, ledger=ledger)
    assert "recorded_hours" in result.missing
    assert "potential_daily_hours" not in _concerns(result)


@pytest.mark.parametrize(
    ("received", "status", "gap", "expected_key"),
    [
        ("200", CalculationStatus.COMPLETE, None, "contractual_balance"),
        ("0", CalculationStatus.COMPLETE, None, "payment_record_missing"),
        ("200", CalculationStatus.INCOMPLETE, "possible_duplicate", "possible_duplicate_payment"),
        ("200", CalculationStatus.COMPLETE, "payment_coverage", "payment_period_unknown"),
    ],
)
def test_ledger_evidence_and_classification(received, status, gap, expected_key, registry):
    findings = [LedgerFinding(kind=gap, date=DAY, record_ids=["receipt-1"])] if gap else []
    assessed = _assess(
        registry,
        ledger=_ledger(received_pkr=received, outstanding_pkr="50", status=status, findings=findings),
    )
    concern = _concerns(assessed)[expected_key]
    assert concern.basis == (
        ConcernBasis.CONTRACTUAL if expected_key == "contractual_balance" else ConcernBasis.RECORD_GAP
    )
    assert "receipt-1" in concern.record_ids
    assert not concern.citations


def test_deterministic_snapshot_and_localized_concern_params(registry):
    first = _assess(registry)
    assert first == _assess(registry)
    assert first.assessment_id != _assess(registry, terms=[term(rate_pkr="251")]).assessment_id
    for locale in LOCALE_KEYS:
        assert all(render_copy(locale, c.message_key, **c.params) for c in first.concerns)
        assert all(render_copy(locale, key) for key in first.missing + first.next_actions)


def _receipt(**changes):
    return DiaryRecord.model_validate(
        {
            "record_id": "receipt-100",
            "user_id": OWNER,
            "employment_id": JOB,
            "idempotency_key": "receipt-123",
            "kind": RecordKind.PAYMENT,
            "payment_type": PaymentType.SALARY,
            "amount_pkr": "800",
            "covers_from": DAY,
            "covers_to": DAY,
            "payment_date": DAY + timedelta(days=6),
        }
        | changes
    )


@pytest.mark.parametrize(
    ("changes", "detected"),
    [
        ({}, True),
        ({"payment_date": DAY + timedelta(days=5)}, False),
        ({"covers_from": None, "covers_to": None}, False),
        ({"user_id": "other-owner"}, False),
        ({"status": RecordStatus.DELETED}, False),
        ({"payment_type": PaymentType.BONUS}, False),
    ],
)
def test_late_receipts_need_date_explicit_coverage_ownership_and_citation(changes, detected, registry):
    terms = [term(payday_weekday="monday")]
    initial = _assess(registry, terms=terms)
    assessment = assess_payment_timing(
        initial,
        profile=job(),
        terms=terms,
        records=[_receipt(**changes)],
        wage_entries=[],
        registry=registry,
        today=TODAY,
    )
    concern = _concerns(assessment).get("potential_late_payment")
    assert bool(concern) == detected
    if concern:
        assert concern.citations[0].provision_id == "fake-pay-deadline"
        assert concern.record_ids == ["receipt-100"]
        assert _concerns(assessment)["contractual_payment_after_payday"].basis == ConcernBasis.CONTRACTUAL
        assert assessment.assessment_id != initial.assessment_id
    assert "potential_late_payment" not in _concerns(initial)


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (date(2026, 9, 1), date(2026, 9, 30), "overdue_payment_record_missing"),
        (date(2026, 9, 18), date(2026, 9, 30), "payment_record_missing"),
        (date(2026, 10, 1), date(2026, 10, 31), "payment_record_missing"),
    ],
)
def test_missing_payment_is_overdue_only_after_a_full_cycle_and_agreed_grace(start, end, expected, registry):
    terms = term(arrangement="monthly", payday_day_of_month=28, grace_days=3)
    ledger = _ledger(start, end, received_pkr="0", outstanding_pkr="500")
    result = _assess(registry, terms=[terms], ledger=ledger, start=start, end=end)
    concern = _concerns(result)[expected]
    assert concern.basis == ConcernBasis.RECORD_GAP
    if expected == "overdue_payment_record_missing":
        assert concern.params["due"] == "2026-10-28"
        for locale in LOCALE_KEYS:
            assert render_copy(locale, expected, **concern.params)


def test_many_late_receipts_share_provision_and_keep_supporting_ids(registry):
    result = assess_payment_timing(
        _assess(registry),
        profile=job(),
        terms=[term()],
        records=[_receipt(), _receipt(record_id="receipt-101", payment_date=DAY + timedelta(days=9))],
        wage_entries=[],
        registry=registry,
        today=TODAY,
    )
    (concern,) = [item for item in result.concerns if item.message_key == "potential_late_payment"]
    assert concern.params["receipt_count"] == "2"
    assert concern.params["paid"] == (DAY + timedelta(days=9)).isoformat()
    assert concern.record_ids == ["receipt-100", "receipt-101"]


def test_assessment_source_revision_identifies_updated_ledger_and_stable_worker_terms(registry):
    first = _assess(registry, ledger=_ledger(received_pkr=Decimal("0")))
    next_check = _assess(registry, ledger=_ledger(received_pkr=Decimal("800.25")))
    recorded = first.sourced_facts["recorded_received_pkr"]
    assert recorded.value == first.facts["recorded_received_pkr"]
    assert recorded.provenance == "system_calculated"
    assert recorded.source_revision != next_check.sourced_facts["recorded_received_pkr"].source_revision
    agreed = first.sourced_facts["agreed_rate_pkr"]
    assert agreed.provenance == "user_reported"
    assert agreed == next_check.sourced_facts["agreed_rate_pkr"]
