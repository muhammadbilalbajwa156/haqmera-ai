"""Document review, uncertainty and equality to the existing ledger."""

from datetime import timedelta
from decimal import Decimal

import pytest

from haqmera.complaints.investigation import investigate
from haqmera.ledger.engine import compute_ledger
from haqmera.runtime.errors import InvalidRequest
from haqmera.schemas.assistant import EmploymentProfile
from haqmera.schemas.diary import Alert, AlertKind, AlertSeverity, CalculationStatus, LedgerResult
from haqmera.schemas.rights import (
    Citation,
    Concern,
    ConcernBasis,
    EmploymentAssessment,
    EvidenceExtraction,
    ExtractedField,
    IssueCategory,
    Jurisdiction,
    LegalSource,
    LegalTopic,
    Provenance,
    SourceCategory,
    VerificationStatus,
)

from .support import AT, DAY, EVIDENCE, JOB, OTHER, USER, FixtureRegistry, evidence, ledger, record, terms


def review(**changes):
    settings = {
        "ledger": None,
        "alerts": [],
        "evidence": [],
        "extractions": [],
        "terms": [],
        "profile": None,
        "assessment": None,
        "registry": None,
        "user_account": None,
        "today": DAY,
        **changes,
    }
    start, end = settings.pop("start", DAY), settings.pop("end", DAY)
    return investigate(USER, JOB, IssueCategory.UNPAID_WAGES, start, end, **settings)


def field(name, value, *, review_status="confirmed", corrected=None, readable=True):
    return ExtractedField(
        name=name, value=value, confidence="low", review=review_status, corrected_value=corrected, readable=readable
    )


def extraction(*fields, owner=USER, evidence_id=EVIDENCE, status="reviewed", identifier="extraction-001"):
    return EvidenceExtraction(
        extraction_id=identifier,
        user_id=owner,
        evidence_id=evidence_id,
        fields=list(fields),
        status=status,
        model_calls=1,
        created_at=AT,
    )


def test_complete_ledger_supplies_decimal_exact_outstanding_and_allocations():
    current = ledger()
    result = review(ledger=current, terms=terms(), evidence=[evidence()])
    assert current.status == CalculationStatus.COMPLETE
    assert result.outstanding_pkr == current.outstanding_pkr == Decimal("449.75")
    facts = {fact.key: fact for fact in result.calculations}
    assert facts["expected_pkr"].value == "1250.00"
    assert facts["authorized_deductions_applied_pkr"].value == "0.00"
    assert facts["outstanding_pkr"].record_ids == current.record_ids
    assert facts[f"received_on:{DAY}"].value == "800.25"
    assert all(fact.provenance == Provenance.SYSTEM_CALCULATED for fact in result.calculations)
    assert result.model_calls == 0


def test_no_data_lists_evidence_gaps_and_keeps_balance_unknown():
    result = review()
    assert result.outstanding_pkr is None
    assert result.confirmed == result.calculations == result.evidence_ids == []
    assert result.missing_evidence == ["no_receipts", "no_contract", "no_attendance", "no_employment_terms"]
    assert "ledger_unavailable" in result.uncertainties
    assert result.next_steps == [
        "review_findings",
        "add_missing_evidence",
        "resolve_uncertainties",
        "prepare_complaint_draft",
    ]


def test_partial_ledger_never_publishes_outstanding_even_if_value_is_present():
    current = ledger(with_terms=False).model_copy(update={"outstanding_pkr": Decimal("5")})
    assert current.status == CalculationStatus.INCOMPLETE
    result = review(ledger=current)
    assert result.outstanding_pkr is None
    assert "ledger_incomplete" in result.uncertainties
    assert all(not item.key.startswith("outstanding") for item in result.calculations)
    assert any(item.key.startswith("received_pkr:") and item.value == "800.25" for item in result.calculations)


@pytest.mark.parametrize(
    "altered",
    [
        {"user_id": OTHER},
        {"employment_id": "other-job"},
        {"period_end": DAY + timedelta(days=1)},
    ],
)
def test_unrelated_ledger_does_not_add_money(altered):
    result = review(ledger=ledger().model_copy(update=altered))
    assert result.calculations == []
    assert result.outstanding_pkr is None


def test_exact_summary_wins_over_duplicated_subwindows():
    start = DAY - timedelta(days=1)
    current = ledger()
    parent = current.model_copy(update={"period_start": start, "outstanding_pkr": Decimal("12")})
    result = review(start=start, ledger=[current, parent, current])
    assert result.outstanding_pkr == Decimal("12")
    assert sum(item.key == "received_pkr" for item in result.calculations) == 1


def test_multiple_periods_do_not_invent_a_full_period_balance():
    start = DAY - timedelta(days=1)
    current = ledger()
    past = current.model_copy(update={"period_start": start, "period_end": start, "days": []})
    result = review(start=start, ledger=[current, past])
    assert result.outstanding_pkr is None
    assert "full_period_ledger_required_for_outstanding" in result.uncertainties
    assert len([fact for fact in result.calculations if fact.key.startswith("received_pkr:")]) == 2


def test_conflicting_duplicate_windows_do_not_double_count_or_choose_a_winner():
    current = ledger()
    changed = current.model_copy(update={"received_pkr": Decimal("5")})
    first = review(ledger=[current, changed])
    assert first == review(ledger=[changed, current])
    assert "conflicting_ledger_windows" in first.uncertainties
    assert first.calculations == []


@pytest.mark.parametrize(
    ("status", "readable", "expected"),
    [
        ("proposed", True, None),
        ("rejected", True, None),
        ("confirmed", True, "800.00"),
        ("confirmed", False, None),
        ("corrected", False, "800.25"),
    ],
)
def test_only_worker_reviewed_values_become_confirmed_facts(status, readable, expected):
    result = review(
        evidence=[evidence()],
        extractions=[
            extraction(field("payment_amount", "800.00", review_status=status, corrected="800.25", readable=readable))
        ],
    )
    if expected is None:
        assert result.confirmed == []
    else:
        fact = result.confirmed[0]
        assert fact.value == expected
        assert fact.provenance == Provenance.DOCUMENT_EXTRACTED
        assert fact.confirmed
        assert fact.evidence_ids == [EVIDENCE]
        assert "document_authenticity_unverified" in result.uncertainties


@pytest.mark.parametrize(
    ("value", "key"),
    [
        ("2026-02-30", "evidence_date_invalid"),
        ("20261015", "evidence_date_invalid"),
        ("2026-10-16", "evidence_date_in_future"),
        ("2026-10-14", "evidence_date_outside_period"),
    ],
)
def test_incorrect_and_out_of_period_dates_create_uncertainties(value, key):
    result = review(evidence=[evidence()], extractions=[extraction(field("payment_date", value))])
    assert key in result.uncertainties
    assert not result.confirmed
    assert result.unverified[0].value == value
    assert result.outstanding_pkr is None


def test_reversed_confirmed_salary_period_is_an_uncertainty():
    result = review(
        evidence=[evidence()],
        extractions=[
            extraction(
                field("salary_period_from", "2026-10-15"),
                field("salary_period_to", "2026-10-14"),
            )
        ],
    )
    assert "evidence_salary_period_reversed" in result.uncertainties


@pytest.mark.parametrize(
    ("amount", "flag"),
    [
        ("800.24", "receipt_amount_differs_from_recorded_payment"),
        ("unknown", "evidence_payment_amount_invalid"),
        ("NaN", "evidence_payment_amount_invalid"),
        ("800.25", None),
    ],
)
def test_compare_only_exact_linked_receipt_amount_and_never_replace_ledger_amount(amount, flag):
    result = review(
        ledger=ledger(),
        evidence=[evidence()],
        extractions=[extraction(field("payment_amount", amount), field("payment_amount_kind", "cash"))],
    )
    known = {"receipt_amount_differs_from_recorded_payment", "evidence_payment_amount_invalid"}
    assert known.intersection(result.uncertainties) == ({flag} if flag else set())
    assert result.outstanding_pkr == Decimal("449.75")


def test_compare_salary_receipt_to_gross_not_partial_allocation():
    paid = record(
        "payment-1",
        "payment",
        amount_pkr="800.25",
        payment_type="salary",
        covers_from=DAY - timedelta(days=1),
        covers_to=DAY,
    )
    result = compute_ledger(
        USER,
        JOB,
        DAY,
        DAY,
        terms=[terms()],
        records=[paid, record("attendance-1", "work_day")],
        wage_entries=[],
        today=DAY,
    )
    assert result.received_pkr == Decimal("400.12")
    reviewed = review(
        ledger=result,
        evidence=[evidence()],
        extractions=[extraction(field("payment_amount", "800.25"))],
    )
    assert "receipt_amount_differs_from_recorded_payment" not in reviewed.uncertainties


@pytest.mark.parametrize("ids", [[], ["payment-1", "payment-2"]])
def test_no_amount_comparison_when_receipt_identity_is_ambiguous(ids):
    current = compute_ledger(
        USER,
        JOB,
        DAY,
        DAY,
        terms=[terms()],
        wage_entries=[],
        today=DAY,
        records=[
            record("attendance-1", "work_day"),
            record("payment-1", "payment", amount_pkr="300"),
            record("payment-2", "payment", amount_pkr="400"),
        ],
    )
    result = review(
        ledger=current,
        evidence=[evidence(linked_record_ids=ids)],
        extractions=[extraction(field("payment_amount", "100"))],
    )
    assert "receipt_amount_differs_from_recorded_payment" not in result.uncertainties


@pytest.mark.parametrize("overrides", [{"user_id": OTHER}, {"status": "deleted"}, {"scan_status": "infected"}])
def test_wrong_owner_deleted_or_infected_attachment_cannot_add_facts(overrides):
    result = review(
        evidence=[evidence(**overrides)],
        extractions=[extraction(field("payment_amount", "800.25"), owner=overrides.get("user_id", USER))],
    )
    assert result.evidence_ids == []
    assert result.confirmed == []


def test_wrong_owner_and_failed_extractions_cannot_add_facts_but_attachment_remains():
    worker_name = field("worker_name", "Worker-provided value")
    result = review(
        evidence=[evidence()],
        extractions=[extraction(worker_name, owner=OTHER), extraction(worker_name, status="failed")],
    )
    assert result.evidence_ids == [EVIDENCE]
    assert result.confirmed == []


def test_conflicting_review_values_and_exact_worker_narrative_are_deterministic():
    a = extraction(field("worker_name", "First reported name"))
    b = extraction(field("worker_name", "Second reported name"), identifier="extraction-002")
    user_account = "  First line.\nSecond line.  "
    result = review(ledger=ledger(), evidence=[evidence()], extractions=[a, b], user_account=user_account)
    assert result == review(ledger=ledger(), evidence=[evidence()], extractions=[b, a], user_account=user_account)
    assert "conflicting_reviewed_extractions" in result.uncertainties
    assert result.user_account == user_account
    assert result.unverified[0].provenance == Provenance.USER_REPORTED
    assert not result.unverified[0].confirmed


def test_monitoring_alerts_are_potential_and_scoped_by_owner_period_and_job():
    alert = Alert(
        alert_id="alert-001",
        user_id=USER,
        employment_id=JOB,
        kind=AlertKind.UNDERPAYMENT,
        severity=AlertSeverity.WARNING,
        dedupe_key="alert-001",
        period_start=DAY,
        period_end=DAY,
        amount_pkr=Decimal("12"),
        record_ids=["payment-1"],
        message_key="underpayment",
    )
    alerts = [
        alert,
        alert.model_copy(update={"alert_id": "alert-002", "user_id": OTHER}),
        alert.model_copy(update={"alert_id": "alert-003", "employment_id": "other-job"}),
        alert.model_copy(update={"alert_id": "alert-004", "period_end": DAY - timedelta(days=2)}),
        alert.model_copy(update={"alert_id": "alert-005", "status": "dismissed"}),
    ]
    result = review(ledger=ledger(), alerts=alerts)
    assert "potential_underpayment" in result.uncertainties
    flags = [fact for fact in result.calculations if fact.key.startswith("alert_")]
    assert len(flags) == 1
    assert not flags[0].confirmed
    assert result.outstanding_pkr == Decimal("449.75")


def test_only_verified_applicable_registry_citations_and_owned_assessment_are_used():
    registry = FixtureRegistry()
    source = LegalSource(
        source_id="source-fixture",
        title="Synthetic source record",
        issuing_authority="Fixture",
        jurisdiction=Jurisdiction.PUNJAB,
        category=SourceCategory.GUIDANCE,
        official_url="https://source.invalid/",
        last_verified=DAY,
        effective_date=DAY,
        verification_status=VerificationStatus.VERIFIED,
    )
    registry.citations[source.source_id] = source
    citation = Citation(
        source_id=source.source_id,
        provision_id="fixture-provision",
        title="Overridden by reviewed registry metadata",
        jurisdiction=Jurisdiction.PUNJAB,
        verification_status=VerificationStatus.VERIFIED,
    )
    assessment = EmploymentAssessment(
        assessment_id="assessment-fixture",
        user_id=USER,
        employment_id=JOB,
        period_start=DAY,
        period_end=DAY,
        jurisdiction=Jurisdiction.PUNJAB,
        missing=["payday"],
        next_actions=["review_terms"],
        concerns=[
            Concern(
                concern_id="fixture-concern",
                basis=ConcernBasis.CONTRACTUAL,
                topic=LegalTopic.WAGE_PAYMENT,
                message_key="fixture",
            ),
        ],
        citations=[
            citation,
            citation.model_copy(update={"source_id": "absent-fixture"}),
            citation.model_copy(update={"verification_status": VerificationStatus.UNVERIFIED}),
        ],
    )
    result = review(registry=registry, assessment=assessment)
    assert [reference.title for reference in result.legal_references] == [source.title]
    assert result.legal_references[0].official_url == source.official_url
    assert "assessment_concern:contractual:wage_payment" in result.uncertainties
    assert "assessment_missing:payday" in result.uncertainties
    assert "review_terms" in result.next_steps
    outsider = review(registry=registry, assessment=assessment.model_copy(update={"user_id": OTHER}))
    assert outsider.legal_references == []


def test_terms_and_profile_retained_as_reported_context():
    profile = EmploymentProfile(
        user_id=USER,
        employment_id=JOB,
        occupation="Warehouse assistant",
        employer_name="Sample workplace",
    )
    result = review(ledger=ledger(), terms=[terms(user_id=OTHER), terms()], profile=profile)
    values = {fact.key: fact for fact in result.unverified}
    assert values["employer_name"].value == "Sample workplace"
    assert values[f"agreed_rate_pkr:{DAY}"].value == "1250.00"
    assert all(not fact.confirmed and fact.provenance == Provenance.USER_REPORTED for fact in values.values())


@pytest.mark.parametrize(
    "altered",
    [
        {"today": DAY - timedelta(days=1)},
        {"start": DAY + timedelta(days=1)},
        {"start": DAY - timedelta(days=367)},
        {"user_account": "a" * 2001},
    ],
)
def test_pure_investigation_validates_bounds(altered):
    with pytest.raises(InvalidRequest):
        review(**altered)


def test_zero_complete_balance_is_preserved():
    result = review(
        ledger=LedgerResult(
            user_id=USER,
            employment_id=JOB,
            period_start=DAY,
            period_end=DAY,
            status=CalculationStatus.COMPLETE,
            expected_pkr=0,
            outstanding_pkr=0,
        )
    )
    assert result.outstanding_pkr == Decimal("0")
    assert [item.value for item in result.calculations if item.key == "outstanding_pkr"] == ["0.00"]


def test_unsigned_generated_contract_does_not_fill_missing_contract_gap():
    result = review(evidence=[evidence(category="employment_contract", title="Employment contract draft")])
    assert "no_contract" in result.missing_evidence
    assert "contract_draft_only" in result.uncertainties
    assert EVIDENCE in result.evidence_ids


def test_explicit_gross_and_net_receipt_preserve_cash_balance_without_false_discrepancy():
    paid = record(
        "payment-1",
        "payment",
        amount_pkr="1000",
        cash_received_pkr="800",
        payment_type="salary",
        covers_from=DAY,
        covers_to=DAY,
    )
    current = compute_ledger(
        USER,
        JOB,
        DAY,
        DAY,
        terms=[terms()],
        records=[paid, record("attendance-1", "work_day", hours_worked="8")],
        wage_entries=[],
        today=DAY,
    )
    result = review(ledger=current, evidence=[evidence()], extractions=[extraction(field("payment_amount", "1000"))])
    assert current.received_pkr == Decimal("800")
    assert result.outstanding_pkr == Decimal("450")
    assert "receipt_amount_differs_from_recorded_payment" not in result.uncertainties
    assert "receipt_amount_type_unknown" in result.uncertainties


def test_late_cash_date_is_kept_when_receipt_is_allocated_to_the_earned_period():
    paid_on = DAY + timedelta(days=7)
    current = compute_ledger(
        USER,
        JOB,
        DAY,
        DAY,
        terms=[terms()],
        wage_entries=[],
        today=paid_on,
        records=[
            record("attendance-1", "work_day", hours_worked="8"),
            record(
                "payment-1",
                "payment",
                amount_pkr="800",
                payment_type="salary",
                payment_date=paid_on,
                covers_from=DAY,
                covers_to=DAY,
            ),
        ],
    )
    result = review(
        ledger=current,
        evidence=[evidence()],
        today=paid_on,
        extractions=[extraction(field("payment_date", paid_on.isoformat()))],
    )
    assert any(fact.key == "payment_date" and fact.value == paid_on.isoformat() for fact in result.confirmed)


@pytest.mark.parametrize(
    ("kind", "amount", "cash", "discrepancy"),
    [
        ("gross", "1000", "800", False),
        ("gross", "800", "800", True),
        ("cash", "800", "800", False),
        ("cash", "1000", "800", True),
        ("cash", "0.00", "0", False),
    ],
)
def test_only_like_reviewed_receipt_components_are_compared(kind, amount, cash, discrepancy):
    paid = record(
        "payment-1",
        "payment",
        amount_pkr="1000",
        cash_received_pkr=cash,
        payment_type="salary",
        covers_from=DAY,
        covers_to=DAY,
    )
    current = compute_ledger(
        USER,
        JOB,
        DAY,
        DAY,
        terms=[terms()],
        records=[paid],
        wage_entries=[],
        today=DAY,
    )
    result = review(
        ledger=current,
        evidence=[evidence()],
        extractions=[extraction(field("payment_amount", amount), field("payment_amount_kind", kind))],
    )
    assert ("receipt_amount_differs_from_recorded_payment" in result.uncertainties) == discrepancy
    assert any(fact.key == "payment_amount" for fact in result.confirmed)
