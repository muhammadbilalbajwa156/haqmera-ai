"""Reconcile worker-owned records without using a model or changing source records."""

import re
from collections import defaultdict
from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise

from haqmera.complaints.legal import ISSUE_TOPICS, Registry, jurisdiction_for_province, relevant_citations
from haqmera.contracts.service import DRAFT_EVIDENCE_TITLE
from haqmera.contracts.versioning import content_hash
from haqmera.ledger.engine import as_of
from haqmera.runtime.errors import InvalidRequest
from haqmera.schemas.assistant import EmploymentProfile
from haqmera.schemas.diary import (
    MAX_AMOUNT,
    Alert,
    AlertStatus,
    CalculationStatus,
    EmploymentTerms,
    LedgerResult,
    ReceiptAllocation,
)
from haqmera.schemas.domain import WorkerProfile
from haqmera.schemas.rights import (
    EmploymentAssessment,
    EvidenceCategory,
    EvidenceExtraction,
    EvidenceItem,
    ExtractedField,
    ExtractedFieldName,
    Fact,
    Investigation,
    IssueCategory,
    Jurisdiction,
    Provenance,
)

_DATE_FIELDS = {
    ExtractedFieldName.PAYMENT_DATE,
    ExtractedFieldName.SALARY_PERIOD_FROM,
    ExtractedFieldName.SALARY_PERIOD_TO,
    ExtractedFieldName.RELEVANT_DATE,
}
_RECEIPTS = {EvidenceCategory.SALARY_RECEIPT, EvidenceCategory.BANK_TRANSFER}
_TOTALS = (
    "expected_pkr",
    "received_pkr",
    "advances_pkr",
    "deductions_pkr",
    "authorized_deductions_applied_pkr",
    "advances_applied_pkr",
    "unexplained_deductions_pkr",
)


def _fact(
    key: str,
    value: object,
    provenance: Provenance,
    *,
    confirmed: bool,
    record_ids: Sequence[str] = (),
    evidence_ids: Sequence[str] = (),
) -> Fact:
    return Fact(
        key=key,
        value=str(value)[:500],
        provenance=provenance,
        confirmed=confirmed,
        record_ids=sorted(set(record_ids))[:200],
        evidence_ids=sorted(set(evidence_ids))[:50],
    )


def _ledger_windows(
    ledger: LedgerResult | Sequence[LedgerResult] | None,
    user_id: str,
    employment_id: str | None,
    start: date,
    end: date,
    uncertainties: set[str],
) -> tuple[list[LedgerResult], bool]:
    supplied = [ledger] if isinstance(ledger, LedgerResult) else ledger or []
    windows: dict[tuple[date, date], LedgerResult] = {}
    for item in supplied:
        if (item.user_id, item.employment_id) != (user_id, employment_id):
            continue
        pair = item.period_start, item.period_end
        if not start <= pair[0] <= pair[1] <= end:
            uncertainties.add("ledger_window_outside_period")
            continue
        existing = windows.get(pair)
        if existing is not None and existing.model_dump(exclude={"computed_at"}) != item.model_dump(
            exclude={"computed_at"}
        ):
            uncertainties.add("conflicting_ledger_windows")
            return [], False
        windows[pair] = item
    if (start, end) in windows:
        return [windows[start, end]], True
    selected = [item for _, item in sorted(windows.items())]
    contiguous = bool(selected) and selected[0].period_start == start and selected[-1].period_end == end
    for a, b in pairwise(selected):
        gap = (b.period_start - a.period_end).days
        if gap <= 0:
            uncertainties.add("overlapping_ledger_windows")
            return [], False
        contiguous = contiguous and gap == 1
    return selected, contiguous


def _ledger_facts(
    windows: list[LedgerResult], covers_period: bool, uncertainties: set[str]
) -> tuple[list[Fact], Decimal | None]:
    if not windows:
        uncertainties.add("ledger_unavailable")
        return [], None
    complete = covers_period and all(w.status == CalculationStatus.COMPLETE for w in windows)
    if not complete:
        uncertainties.add("ledger_incomplete")
    facts = []
    outstanding = None
    if complete and all(w.outstanding_pkr is not None for w in windows):
        # Combining independently reconciled balances can change how period offsets apply.
        # An exact-period ledger is the source of truth for its outstanding total.
        if len(windows) == 1:
            outstanding = windows[0].outstanding_pkr
        else:
            uncertainties.add("full_period_ledger_required_for_outstanding")
    for window in windows:
        for gap in window.missing_inputs:
            uncertainties.add(f"ledger_missing_{gap}")
        amounts = {key: getattr(window, key) for key in _TOTALS}
        if outstanding is not None:
            amounts["outstanding_pkr"] = outstanding
        for key, amount in amounts.items():
            if amount is None:
                continue
            if not complete or len(windows) != 1:
                key = f"{key}:{window.period_start}..{window.period_end}"
            facts.append(
                _fact(
                    key,
                    format(amount, ".2f"),
                    Provenance.SYSTEM_CALCULATED,
                    confirmed=True,
                    record_ids=window.record_ids,
                )
            )
        for day in sorted(window.days, key=lambda d: d.work_date):
            if day.received_pkr:
                facts.append(
                    _fact(
                        f"received_on:{day.work_date}",
                        format(day.received_pkr, ".2f"),
                        Provenance.SYSTEM_CALCULATED,
                        confirmed=True,
                        record_ids=day.record_ids,
                    )
                )
            if day.calculation is not None and day.expected_pkr is not None:
                amounts = {"expected_on": day.expected_pkr, "regular_on": day.calculation.regular_pkr}
                if day.overtime_hours:
                    amounts["overtime_on"] = day.calculation.overtime_pkr
                facts.extend(
                    _fact(
                        f"{key}:{day.work_date}",
                        format(amount, ".2f"),
                        Provenance.SYSTEM_CALCULATED,
                        confirmed=True,
                        record_ids=day.record_ids,
                    )
                    for key, amount in amounts.items()
                )
    return facts, outstanding


def _reviewed_value(field: ExtractedField) -> str | None:
    if field.review == "corrected":
        return field.corrected_value
    if field.review == "confirmed" and field.readable:
        return field.value
    return None


def _invalid_evidence_dates(
    values: dict[ExtractedFieldName, set[str]],
    start: date,
    end: date,
    today: date,
    receipts: Sequence[ReceiptAllocation],
    uncertainties: set[str],
) -> set[tuple[ExtractedFieldName, str]]:
    invalid = set()
    dates: dict[ExtractedFieldName, set[date]] = defaultdict(set)
    for name in _DATE_FIELDS & values.keys():
        for raw in values[name]:
            try:
                day = date.fromisoformat(raw)
                if day.isoformat() != raw:
                    raise ValueError
            except ValueError:
                uncertainties.add("evidence_date_invalid")
                invalid.add((name, raw))
                continue
            dates[name].add(day)
            if day > today:
                uncertainties.add("evidence_date_in_future")
                invalid.add((name, raw))
            elif name == ExtractedFieldName.PAYMENT_DATE and receipts:
                if all(receipt.paid_on != day for receipt in receipts):
                    uncertainties.add("receipt_date_differs_from_recorded_payment")
                    invalid.add((name, raw))
            elif day < start or day > end:
                uncertainties.add("evidence_date_outside_period")
                invalid.add((name, raw))

    first, last = ExtractedFieldName.SALARY_PERIOD_FROM, ExtractedFieldName.SALARY_PERIOD_TO
    for first_date in dates[first]:
        for last_date in dates[last]:
            if first_date > last_date:
                uncertainties.add("evidence_salary_period_reversed")
                invalid.update(((first, first_date.isoformat()), (last, last_date.isoformat())))
    return invalid


def _invalid_evidence_amounts(
    values: set[str],
    kinds: set[str],
    receipts: Sequence[ReceiptAllocation],
    uncertainties: set[str],
) -> set[str]:
    kind = next(iter(kinds)) if len(kinds) == 1 else None
    if kind not in {"gross", "cash"}:
        if values:
            uncertainties.add("receipt_amount_type_unknown")
        comparable = None
    elif len(receipts) == 1:
        comparable = receipts[0].gross_pkr if kind == "gross" else receipts[0].cash_pkr
        if values and comparable is None:
            uncertainties.add("receipt_amount_component_unavailable")
    else:
        comparable = None
    invalid = set()
    for value in values:
        minimum = Decimal("0") if kind == "cash" else Decimal("0.01")
        if not re.fullmatch(r"[0-9]{1,8}(?:\.[0-9]{1,2})?", value) or not minimum <= Decimal(value) <= MAX_AMOUNT:
            uncertainties.add("evidence_payment_amount_invalid")
            invalid.add(value)
        elif comparable is not None and Decimal(value) != comparable:
            uncertainties.add("receipt_amount_differs_from_recorded_payment")
    return invalid


def _document_facts(
    evidence: dict[str, EvidenceItem],
    extractions: Sequence[EvidenceExtraction],
    windows: list[LedgerResult],
    start: date,
    end: date,
    today: date,
    uncertainties: set[str],
) -> list[Fact]:
    values_by_evidence: dict[str, dict[ExtractedFieldName, set[str]]] = defaultdict(lambda: defaultdict(set))
    for extraction in extractions:
        item = evidence.get(extraction.evidence_id)
        if item is None or extraction.user_id != item.user_id or extraction.status == "failed":
            continue
        for field in extraction.fields:
            value = _reviewed_value(field)
            if value is not None and value.strip():
                values_by_evidence[item.evidence_id][field.name].add(value.strip())
    facts = []
    receipts = {tuple(receipt.record_ids): receipt for window in windows for receipt in window.receipt_allocations}
    used_ids = {record_id for window in windows for record_id in window.record_ids}
    for evidence_id, values in sorted(values_by_evidence.items()):
        item = evidence[evidence_id]
        linked = set(item.linked_record_ids) & used_ids
        matches = [
            receipt
            for ids, receipt in receipts.items()
            if linked.intersection(ids) or evidence_id in receipt.evidence_ids
        ]
        linked.update(identifier for receipt in matches for identifier in receipt.record_ids)
        invalid = _invalid_evidence_dates(values, start, end, today, matches, uncertainties)
        invalid_amounts = _invalid_evidence_amounts(
            values.get(ExtractedFieldName.PAYMENT_AMOUNT, set()),
            values.get(ExtractedFieldName.PAYMENT_AMOUNT_KIND, set()),
            matches if item.category in _RECEIPTS else [],
            uncertainties,
        )
        invalid.update((ExtractedFieldName.PAYMENT_AMOUNT, amount) for amount in invalid_amounts)
        for name, reviewed in sorted(values.items()):
            if name == ExtractedFieldName.PAYMENT_AMOUNT_KIND:
                continue
            if len(reviewed) > 1:
                uncertainties.add("conflicting_reviewed_extractions")
            for value in sorted(reviewed):
                facts.append(
                    _fact(
                        name,
                        value,
                        Provenance.DOCUMENT_EXTRACTED,
                        confirmed=len(reviewed) == 1 and (name, value) not in invalid,
                        evidence_ids=[evidence_id],
                        record_ids=sorted(linked),
                    )
                )
    return facts


def _profile_facts(profile: EmploymentProfile | WorkerProfile | None) -> dict[str, object]:
    if isinstance(profile, EmploymentProfile):
        return {
            "employer_name": profile.employer_name,
            "occupation": profile.occupation,
            "employment_type": profile.employment_type,
            "province": profile.province,
            "district": profile.district,
            "employment_start": profile.start_date,
        }
    if isinstance(profile, WorkerProfile):
        job = profile.employment
        return {
            "worker_name": profile.display_name,
            "employer_name": job.employer_name,
            "occupation": job.occupation,
            "province": job.province,
            "district": job.city,
            "employment_start": job.start_date,
        }
    return {}


def _reported_facts(
    profile: EmploymentProfile | WorkerProfile | None,
    terms: Sequence[EmploymentTerms],
    assessment: EmploymentAssessment | None,
    user_account: str | None,
    uncertainties: set[str],
) -> list[Fact]:
    facts = _profile_facts(profile)
    if assessment is not None:
        for concern in assessment.concerns:
            uncertainties.add(f"assessment_concern:{concern.basis}:{concern.topic}")
        uncertainties.update(f"assessment_missing:{item}" for item in assessment.missing)
    reported = [
        _fact(key[:80], value, Provenance.USER_REPORTED, confirmed=False)
        for key, value in sorted(facts.items())
        if value is not None
    ]
    for term in sorted(terms, key=lambda item: (item.effective_from, item.terms_id)):
        for name, value in (
            ("arrangement", term.arrangement),
            ("rate_pkr", format(term.rate_pkr, ".2f")),
            ("standard_hours_per_day", term.standard_hours_per_day),
            ("working_days_per_week", term.working_days_per_week),
            ("working_days_per_month", term.working_days_per_month),
            ("overtime_multiplier", term.overtime_multiplier),
        ):
            if value is not None:
                reported.append(
                    _fact(
                        f"agreed_{name}:{term.effective_from}",
                        value,
                        Provenance.USER_REPORTED,
                        confirmed=False,
                        record_ids=[term.terms_id],
                    )
                )
    if user_account:
        reported.extend(
            _fact("worker_account", user_account[i : i + 500], Provenance.USER_REPORTED, confirmed=False)
            for i in range(0, len(user_account), 500)
        )
    return reported


def _alert_facts(
    alerts: Sequence[Alert], user_id: str, employment_id: str | None, start: date, end: date, uncertainties: set[str]
) -> list[Fact]:
    result = []
    for alert in sorted(alerts, key=lambda item: item.alert_id):
        if (
            (alert.user_id, alert.employment_id) != (user_id, employment_id)
            or alert.status not in {AlertStatus.ACTIVE, AlertStatus.READ}
            or (alert.period_start is None and alert.period_end is None)
            or (alert.period_start is not None and alert.period_start > end)
            or (alert.period_end is not None and alert.period_end < start)
        ):
            continue
        uncertainties.add(f"potential_{alert.kind}")
        if alert.amount_pkr is not None:
            result.append(
                _fact(
                    f"alert_{alert.kind}",
                    format(alert.amount_pkr, ".2f"),
                    Provenance.SYSTEM_CALCULATED,
                    confirmed=False,
                    record_ids=alert.record_ids,
                )
            )
    return result


def investigate(
    user_id: str,
    employment_id: str | None,
    issue: IssueCategory,
    start: date,
    end: date,
    *,
    ledger: LedgerResult | Sequence[LedgerResult] | None,
    alerts: Sequence[Alert],
    evidence: Sequence[EvidenceItem],
    extractions: Sequence[EvidenceExtraction],
    terms: EmploymentTerms | Sequence[EmploymentTerms] | None,
    profile: EmploymentProfile | WorkerProfile | None,
    assessment: EmploymentAssessment | None,
    registry: Registry | None,
    user_account: str | None,
    today: date,
) -> Investigation:
    if not start <= end <= today or end - start > timedelta(days=366) or len(user_account or "") > 2000:
        raise InvalidRequest()
    if profile is not None and (
        profile.user_id != user_id
        or (isinstance(profile, EmploymentProfile) and profile.employment_id != employment_id)
    ):
        profile = None
    if assessment is not None and (
        (assessment.user_id, assessment.employment_id, assessment.period_start, assessment.period_end)
        != (user_id, employment_id, start, end)
    ):
        assessment = None
    uncertainties: set[str] = set()
    windows, covers_period = _ledger_windows(ledger, user_id, employment_id, start, end, uncertainties)
    calculations, outstanding = _ledger_facts(windows, covers_period, uncertainties)
    calculations.extend(_alert_facts(alerts, user_id, employment_id, start, end, uncertainties))
    items = {
        item.evidence_id: item
        for item in evidence
        if item.user_id == user_id and item.status == "active" and item.scan_status != "infected"
    }
    documents = _document_facts(items, extractions, windows, start, end, today, uncertainties)
    if documents:
        uncertainties.add("document_authenticity_unverified")
    supplied_terms = [terms] if isinstance(terms, EmploymentTerms) else terms or []
    selected_terms = [
        term
        for term in supplied_terms
        if (term.user_id, term.employment_id) == (user_id, employment_id)
        and term.effective_from <= end
        and (term.effective_to is None or term.effective_to > start)
    ]
    reported = _reported_facts(profile, selected_terms, assessment, user_account, uncertainties)

    jurisdiction = assessment.jurisdiction if assessment else None
    if jurisdiction is None and (province := _profile_facts(profile).get("province")):
        jurisdiction = jurisdiction_for_province(str(province))
    candidates = list(assessment.citations) if assessment else []
    if assessment is not None:
        candidates.extend(citation for concern in assessment.concerns for citation in concern.citations)
    if registry is not None and jurisdiction is not None:
        topic = ISSUE_TOPICS[issue]
        scopes = list(dict.fromkeys((jurisdiction, Jurisdiction.FEDERAL)))
        candidates.extend(
            row.citation for row in registry.search("", jurisdictions=scopes, topics=[topic], on_date=end, limit=5)
        )
    legal = relevant_citations(registry, candidates, start, end, jurisdiction)
    categories = {item.category for item in items.values()}
    missing = []
    if not categories.intersection(_RECEIPTS):
        missing.append("no_receipts")
    contracts = [item for item in items.values() if item.category == EvidenceCategory.EMPLOYMENT_CONTRACT]
    if not any(item.title != DRAFT_EVIDENCE_TITLE for item in contracts):
        missing.append("no_contract")
        if contracts:
            uncertainties.add("contract_draft_only")
    if not any(day.worked is not None for window in windows for day in window.days):
        missing.append("no_attendance")
    if not selected_terms:
        missing.append("no_employment_terms")
    next_steps = ["review_findings"]
    if missing:
        next_steps.append("add_missing_evidence")
    if uncertainties - {"document_authenticity_unverified"}:
        next_steps.append("resolve_uncertainties")
    if assessment is not None:
        next_steps.extend(assessment.next_actions)
    next_steps.append("prepare_complaint_draft")
    snapshot = Investigation(
        investigation_id="pending",
        user_id=user_id,
        employment_id=employment_id,
        issue=issue,
        period_start=start,
        period_end=end,
        jurisdiction=jurisdiction,
        user_account=user_account,
        confirmed=[fact for fact in documents if fact.confirmed],
        unverified=[*reported, *(fact for fact in documents if not fact.confirmed)],
        calculations=calculations,
        evidence_ids=sorted(items),
        missing_evidence=missing,
        legal_references=legal,
        assessment_concerns=assessment.concerns if assessment else [],
        uncertainties=sorted(uncertainties),
        next_steps=list(dict.fromkeys(next_steps)),
        outstanding_pkr=outstanding,
        created_at=as_of(today),
    )
    # Preserve the worker's exact narrative, including surrounding whitespace.
    snapshot = snapshot.model_copy(update={"user_account": user_account})
    return snapshot.model_copy(update={"investigation_id": content_hash(snapshot)})
