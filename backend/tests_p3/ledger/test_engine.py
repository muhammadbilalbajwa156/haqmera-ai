from datetime import date, timedelta
from decimal import Decimal
from random import Random

import pytest

from evaluations.data import load_jsonl
from evaluations.phase3.run_ledger_eval import LedgerScenario, check_ledger
from haqmera.ledger.analytics import analyse
from haqmera.ledger.engine import compute_ledger, resolve_terms
from haqmera.schemas.diary import DiaryRecord, EmploymentTerms, Granularity
from haqmera.schemas.domain import WageEntry

USER, JOB = "worker", "primary-job"
D1 = date(2026, 10, 31)
D2 = date(2026, 11, 1)
D3 = date(2026, 11, 2)
D4 = date(2026, 11, 3)
ZERO = Decimal("0")


def term(**extra):
    return EmploymentTerms.model_validate(
        {
            "user_id": USER,
            "employment_id": JOB,
            "terms_id": "terms-01",
            "arrangement": "daily",
            "rate_pkr": "1200",
            "effective_from": D1,
            **extra,
        }
    )


def record(index, kind, day, **extra):
    return DiaryRecord.model_validate(
        {
            "user_id": USER,
            "employment_id": JOB,
            "record_id": f"record-{index:03}",
            "idempotency_key": str(index),
            "kind": kind,
            "work_date": day,
            **extra,
        }
    )


def wage(index, day, amount, **extra):
    return WageEntry.model_validate(
        {
            "user_id": USER,
            "employment_id": JOB,
            "entry_id": f"wage-{index:03}",
            "idempotency_key": str(index),
            "source_request_id": str(index),
            "work_date": day,
            "amount_received_pkr": amount,
            **extra,
        }
    )


CASES = list(load_jsonl("ledger_golden.jsonl", LedgerScenario))


@pytest.mark.parametrize("case", CASES, ids=[case.id for case in CASES])
def test_ledger_goldens(case):
    assert not check_ledger(case)


def test_terms_resolve_exclusive_end_and_latest_effective_date():
    old = term(effective_to=D3)
    new = term(terms_id="terms-02", effective_from=D2, effective_to=D4)
    assert resolve_terms([new, old], D1) == old
    assert resolve_terms([old, new], D2) == new
    assert resolve_terms([new, old], D3) == new
    assert resolve_terms([old, new], D4) is None
    assert resolve_terms([], D1) is None


def test_ledger_output_and_breakdown_are_stable_and_exclude_private_fields():
    terms = [term(standard_hours_per_day="8", overtime_multiplier="1.5", overtime_rule_source="worker_contract")]
    records = [
        record(1, "overtime", D2, overtime_hours="2"),
        record(2, "deduction", D3, amount_pkr="100", deduction_reason="private reason"),
        record(3, "note", D1, note="private text"),
        record(4, "advance", D2, amount_pkr="50"),
    ]
    wages = [wage(1, D2, "1300"), wage(2, D3, "1200")]
    actual = compute_ledger(USER, JOB, D1, D3, terms=terms, records=records, wage_entries=wages, today=D3)
    permuted = compute_ledger(
        USER, JOB, D1, D3, terms=iter(terms), records=reversed(records), wage_entries=reversed(wages), today=D3
    )
    assert actual == permuted
    assert actual.record_ids == [*(record.record_id for record in records), *(entry.entry_id for entry in wages)]
    assert actual.days[1].difference_pkr == Decimal("-350")
    breakdown = "\n".join(actual.breakdown)
    assert "1200.00" in breakdown and "× 1.5 = 1650.00" in breakdown
    assert "cash received 1200.00" in breakdown and "withheld 100.00" in breakdown
    assert "max(2850.00 − 2500.00 − 0.00 − 50.00, 0) = 300.00" in breakdown
    assert "private" not in breakdown


def test_range_with_no_records_has_empty_analytics():
    result = analyse(
        USER,
        JOB,
        D1,
        D4,
        Granularity.DAY,
        terms=[term()],
        records=[record(1, "work_day", D1, status="deleted"), record(2, "work_day", D2, employment_id="other-job")],
        wage_entries=[],
        today=D4,
    )
    assert not result.has_records
    assert result.series == []
    assert result.totals.record_ids == []


def test_note_only_range_has_records_but_no_inferred_work():
    result = analyse(
        USER, JOB, D1, D1, Granularity.DAY, terms=[], records=[record(1, "note", D1)], wage_entries=[], today=D1
    )
    assert result.has_records and result.totals.record_ids == ["record-001"]
    assert result.series[0].days_worked == 0 and result.series[0].expected_pkr == ZERO


@pytest.mark.parametrize(
    ("granularity", "dates", "expected", "received", "underpaid"),
    [
        (Granularity.DAY, [D1, D2, D3, D4], [1200, 0, 1200, 1200], [1000, 0, 1200, 700], [1, 0, 0, 1]),
        (Granularity.WEEK, [date(2026, 10, 26), D3], [1200, 2400], [1000, 1900], [1, 1]),
        (Granularity.MONTH, [date(2026, 10, 1), D2], [1200, 2400], [1000, 1900], [1, 1]),
    ],
)
def test_analytics_bins_on_pakistan_calendar(granularity, dates, expected, received, underpaid):
    result = analyse(
        USER,
        JOB,
        D1,
        D4,
        granularity,
        terms=(term() for _ in range(1)),
        records=[record(1, "holiday", D2)],
        wage_entries=iter([wage(1, D1, "1000"), wage(2, D3, "1200"), wage(3, D4, "700")]),
        today=D4,
    )
    assert result.has_records
    assert [p.period_start for p in result.series] == dates
    assert [p.expected_pkr for p in result.series] == expected
    assert [p.received_pkr for p in result.series] == received
    assert [p.underpaid_days for p in result.series] == underpaid


def test_analytics_preserves_incomplete_amounts_by_bucket():
    result = analyse(
        USER,
        JOB,
        D1,
        D3,
        Granularity.DAY,
        terms=[term(arrangement="hourly")],
        records=[],
        wage_entries=[wage(1, D1, "1000"), wage(2, D3, "1200", hours_worked="1")],
        today=D3,
    )
    assert result.status == "incomplete"
    assert result.missing_inputs == ["hours_worked"]
    assert [p.expected_pkr for p in result.series] == [None, ZERO, Decimal("1200.00")]
    assert [p.outstanding_pkr for p in result.series] == [None, ZERO, ZERO]


def test_no_future_day_contribution_and_reversed_period():
    with pytest.raises(ValueError, match="start"):
        compute_ledger(USER, JOB, D4, D1, terms=[], records=[], wage_entries=[], today=D3)
    ledger = compute_ledger(USER, JOB, D4, D4, terms=[term()], records=[], wage_entries=[wage(1, D4, "1200")], today=D3)
    assert ledger.days[0].worked is None and ledger.record_ids == []


def test_explicit_coverage_can_be_partitioned_without_losing_cents():
    records = [record(1, "payment", D4, payment_type="salary", amount_pkr="23.11", covers_from=D1, covers_to=D4)]
    parts = [
        compute_ledger(USER, JOB, day, day, terms=[], records=records, wage_entries=[], today=D4).received_pkr
        for day in (D1, D2, D3, D4)
    ]
    assert parts == list(map(Decimal, ["5.78", "5.78", "5.78", "5.77"]))
    assert sum(parts, ZERO) == Decimal("23.11")


def test_day_lines_reconcile_for_generated_arrangements_and_payments():
    random = Random(67)  # noqa: S311 - reproducible test inputs
    terms = [
        term(arrangement="hourly", rate_pkr="108.25", effective_to=D3),
        term(terms_id="terms-02", arrangement="weekly", rate_pkr="6000", working_days_per_week=7, effective_from=D3),
    ]
    end = D4 + timedelta(days=14)
    for _ in range(40):
        records, entries = [], []
        for index in range((end - D1).days + 1):
            day = D1 + timedelta(days=index)
            if random.randrange(2):
                cents = Decimal(random.randrange(700_00, 1500_00)).scaleb(-2)
                entries.append(wage(index, day, cents, hours_worked=Decimal(random.randrange(1, 17)) / 2))
            if random.randrange(3) == 0:
                records.append(record(index, "deduction", day, amount_pkr="17.15"))
        records.append(
            record(41, "payment", end, payment_type="salary", amount_pkr="974.11", covers_from=D1, covers_to=end)
        )
        records.append(record(42, "advance", end, amount_pkr="220.77"))
        result = analyse(
            USER, JOB, D1, end, Granularity.WEEK, terms=terms, records=records, wage_entries=entries, today=end
        )
        ledger = result.totals
        assert ledger.status == "complete"
        assert sum((d.expected_pkr for d in ledger.days), ZERO) == ledger.expected_pkr
        assert sum((d.received_pkr for d in ledger.days), ZERO) == ledger.received_pkr
        assert sum((d.deducted_pkr for d in ledger.days), ZERO) == ledger.deductions_pkr
        assert sum((d.difference_pkr for d in ledger.days), ZERO) == ledger.received_pkr - ledger.expected_pkr
        assert sum((p.expected_pkr or ZERO for p in result.series), ZERO) == ledger.expected_pkr
        assert sum((p.received_pkr for p in result.series), ZERO) == ledger.received_pkr
        assert sum(p.days_worked for p in result.series) == ledger.days_worked
        assert sum((p.hours_worked for p in result.series), ZERO) == ledger.hours_worked
        assert ledger.advances_applied_pkr == min(
            sum((d.advance_offset_pkr + d.unlinked_advance_pkr for d in ledger.days), ZERO),
            max(ledger.expected_pkr - ledger.received_pkr, ZERO),
        )
        assert ledger.outstanding_pkr == max(
            ledger.expected_pkr - ledger.received_pkr - ledger.advances_applied_pkr, ZERO
        )
        assert ledger.overpaid_pkr == max(ledger.received_pkr - ledger.expected_pkr, ZERO)


def test_same_idempotency_key_reconciles_legacy_and_diary_payment_once():
    entry = wage(1, D1, "300", idempotency_key="shared-key")
    records = [
        record(1, "payment", D1, amount_pkr="300", idempotency_key="shared-key"),
        record(2, "payment", D1, amount_pkr="300", idempotency_key="distinct-key", separate_receipt=True),
    ]
    result = compute_ledger(USER, JOB, D1, D1, terms=[term()], records=records, wage_entries=[entry], today=D1)
    assert result.received_pkr == Decimal("600.00")
    assert result.record_ids == ["record-001", "record-002", "wage-001"]
    assert any("already included" in line for line in result.breakdown)


def test_undated_note_uses_pakistan_creation_date():
    note = record(1, "note", None, created_at="2026-10-31T20:00:00Z")
    result = analyse(USER, JOB, D2, D2, Granularity.DAY, terms=[], records=[note], wage_entries=[], today=D2)
    assert result.has_records
    assert result.totals.record_ids == ["record-001"]
    assert result.totals.days[0].worked is None


def test_audit_ambiguous_cross_source_receipt_requires_review():
    entry = wage(1, D1, "800")
    payment = record(2, "payment", D1, amount_pkr="800")
    ledger = compute_ledger(USER, JOB, D1, D1, terms=[term()], records=[payment], wage_entries=[entry], today=D1)

    assert ledger.status == "incomplete"
    assert ledger.received_pkr == Decimal("800")
    assert ledger.outstanding_pkr is None
    assert ledger.findings[0].kind == "possible_duplicate"
    assert ledger.findings[0].record_ids == [payment.record_id, entry.entry_id]


@pytest.mark.parametrize("payment_type", ["wage", "partial", "salary", "bonus"])
def test_audit_explicit_cross_source_receipt_link_deduplicates(payment_type):
    entry = wage(1, D1, "800")
    payment = record(2, "payment", D1, amount_pkr="800", payment_type=payment_type, linked_wage_entry_id=entry.entry_id)
    ledger = compute_ledger(USER, JOB, D1, D1, terms=[term()], records=[payment], wage_entries=[entry], today=D1)

    assert ledger.received_pkr == Decimal("800")
    assert ledger.record_ids == [payment.record_id, entry.entry_id]
    assert not ledger.findings


def test_audit_unallocated_salary_stays_on_receipt_day_across_windows():
    records = [record(i, "work_day", day) for i, day in enumerate((D2, D3, D4))]
    records.append(record(4, "payment", None, payment_date=D4, payment_type="salary", amount_pkr="90"))
    inputs = dict(terms=[term()], records=records, wage_entries=[], today=D4)
    full = compute_ledger(USER, JOB, D2, D4, **inputs)
    split = [compute_ledger(USER, JOB, day, day, **inputs) for day in (D2, D3, D4)]

    assert [day.received_pkr for day in full.days] == [ZERO, ZERO, Decimal("90")]
    assert [part.received_pkr for part in split] == [day.received_pkr for day in full.days]
    assert [(finding.kind, finding.date) for finding in full.findings] == [("payment_coverage", D4)]


def test_audit_withholding_does_not_subtract_cash_already_withheld():
    records = [
        record(1, "payment", D1, amount_pkr="1100"),
        record(2, "deduction", D1, amount_pkr="100", deduction_reason="Recorded on payslip"),
        record(3, "work_day", D1),
    ]
    inputs = dict(terms=[term()], wage_entries=[], today=D1)
    ledger = compute_ledger(USER, JOB, D1, D1, records=records, **inputs)
    assert ledger.received_pkr == Decimal("1100")
    assert ledger.deductions_pkr == Decimal("100")
    assert ledger.outstanding_pkr == Decimal("100")
    records[1] = record(2, "deduction", D1, amount_pkr="100", deduction_authorized=True)
    authorized = compute_ledger(USER, JOB, D1, D1, records=records, **inputs)
    assert authorized.received_pkr == Decimal("1100")
    assert authorized.outstanding_pkr == ZERO


def test_audit_hourly_attendance_total_already_includes_overtime():
    terms = [
        term(
            arrangement="hourly",
            rate_pkr="100",
            standard_hours_per_day=8,
            overtime_multiplier="1.5",
            overtime_rule_source="worker_contract",
        )
    ]
    records = [record(1, "work_day", D1, hours_worked="10"), record(2, "overtime", D1, overtime_hours="2")]
    ledger = compute_ledger(USER, JOB, D1, D1, terms=terms, records=records, wage_entries=[], today=D1)

    assert ledger.hours_worked == Decimal("10")
    assert ledger.expected_pkr == Decimal("1100")
    assert ledger.days[0].regular_hours == Decimal("8")


def test_audit_proration_reconciles_residual_on_stable_recorded_workday():
    worked = (D2, D4, D4 + timedelta(days=4))
    terms = [term(arrangement="monthly", rate_pkr="100", working_days_per_month=3)]
    records = [record(i, "work_day", day) for i, day in enumerate(worked)]
    records.append(
        record(
            4,
            "payment",
            worked[-1],
            amount_pkr="100",
            payment_type="salary",
            covers_from=worked[0],
            covers_to=worked[-1],
        )
    )
    inputs = dict(terms=terms, records=records, wage_entries=[], today=worked[-1])
    ledger = compute_ledger(USER, JOB, worked[0], worked[-1], **inputs)

    assert ledger.expected_pkr == Decimal("100")
    assert ledger.overpaid_pkr == ZERO
    expected = [Decimal("33.34"), Decimal("33.33"), Decimal("33.33")]
    assert [day.expected_pkr for day in ledger.days if day.worked] == expected
    assert [compute_ledger(USER, JOB, day, day, **inputs).expected_pkr for day in worked] == expected


def test_audit_linked_advance_reconciles_on_work_date_instead_of_cash_date():
    records = [
        record(1, "advance", D2, payment_date=D1, amount_pkr="300"),
        record(2, "work_day", D2),
    ]
    inputs = dict(terms=[term(rate_pkr="1000")], records=records, wage_entries=[], today=D2)
    cash = compute_ledger(USER, JOB, D1, D1, **inputs)
    narrow = analyse(USER, JOB, D2, D2, Granularity.DAY, **inputs)
    both = compute_ledger(USER, JOB, D1, D2, **inputs)

    assert narrow.totals.outstanding_pkr == both.outstanding_pkr == Decimal("700")
    assert narrow.series[0].outstanding_pkr == Decimal("700")
    assert cash.advances_pkr == both.advances_pkr == Decimal("300")
    assert narrow.totals.advances_pkr == cash.advances_applied_pkr == ZERO
    assert narrow.totals.advances_applied_pkr == Decimal("300")


def test_audit_salary_without_attendance_cannot_show_overpayment():
    terms = [term(arrangement="monthly", rate_pkr="90", working_days_per_month=3)]
    records = [record(1, "payment", D4, amount_pkr="90", payment_type="salary")]
    ledger = compute_ledger(USER, JOB, D2, D4, terms=terms, records=records, wage_entries=[], today=D4)

    assert ledger.status == "incomplete"
    assert ledger.received_pkr == Decimal("90")
    assert ledger.expected_pkr is ledger.outstanding_pkr is ledger.overpaid_pkr is None
    assert "attendance" in ledger.missing_inputs


def test_gross_payment_fields_are_validated_and_old_cash_remains_readable():
    from pydantic import ValidationError

    from haqmera.schemas.diary import DiaryRecordInput, DiaryRecordPatch

    old = record(1, "payment", D1, amount_pkr="1100")
    assert "cash_received_pkr" not in old.model_dump()
    assert DiaryRecord.model_validate(old.model_dump()) == old

    with pytest.raises(ValidationError, match="cannot exceed its gross amount"):
        DiaryRecordInput(kind="payment", work_date=D1, amount_pkr="1200", cash_received_pkr="1300")
    with pytest.raises(ValidationError, match="only applies to a deduction"):
        DiaryRecordInput(kind="payment", work_date=D1, amount_pkr="1200", deduction_authorized=True)

    gross = record(2, "payment", D1, amount_pkr="1200", cash_received_pkr="1100")
    ledger = compute_ledger(
        USER, JOB, D1, D1, terms=[term()], records=[gross, record(3, "work_day", D1)], wage_entries=[], today=D1
    )
    assert ledger.received_pkr == Decimal("1100")
    assert ledger.outstanding_pkr == Decimal("100")
    assert "cash_received_pkr" not in DiaryRecordPatch(base_version=1).model_dump()
    assert DiaryRecordPatch(base_version=1, cash_received_pkr=None).model_dump(exclude_unset=True) == {
        "base_version": 1,
        "cash_received_pkr": None,
    }


def test_work_day_hours_are_validated_and_separate_legacy_conflicts_are_incomplete():
    from pydantic import ValidationError

    from haqmera.schemas.diary import DiaryRecordInput

    with pytest.raises(ValidationError, match="cannot exceed total"):
        DiaryRecordInput(kind="work_day", work_date=D1, hours_worked="6", overtime_hours="7")
    records = [record(1, "work_day", D1, hours_worked="6"), record(2, "overtime", D1, overtime_hours="7")]
    ledger = compute_ledger(USER, JOB, D1, D1, terms=[term()], records=records, wage_entries=[], today=D1)
    assert ledger.status == "incomplete"
    assert "overtime_exceeds_total" in ledger.missing_inputs


def test_structured_receipt_keeps_linked_identity_gross_cash_and_partial_earned_allocation():
    payment = record(
        1,
        "payment",
        D2,
        amount_pkr="1000",
        cash_received_pkr="800",
        payment_type="salary",
        payment_date=D4,
        covers_from=D1,
        covers_to=D2,
        evidence_ids=["supporting-receipt"],
        linked_wage_entry_id="wage-001",
    )
    current = compute_ledger(
        USER,
        JOB,
        D2,
        D2,
        terms=[term()],
        records=[payment],
        wage_entries=[wage(1, D4, "800")],
        today=D4,
    )
    (receipt,) = current.receipt_allocations
    assert receipt.record_ids == ["record-001", "wage-001"]
    assert receipt.evidence_ids == ["supporting-receipt"]
    assert (receipt.earned_start, receipt.earned_end, receipt.paid_on) == (D1, D2, D4)
    assert (receipt.gross_pkr, receipt.cash_pkr) == (Decimal("1000"), Decimal("800"))
    assert receipt.allocated_cash_pkr == current.received_pkr == Decimal("400")
