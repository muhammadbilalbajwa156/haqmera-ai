"""Render synthetic Phase 4/5 examples with the production PDF code."""

from datetime import UTC, date, datetime
from hashlib import sha256
from pathlib import Path

from haqmera.complaints.investigation import investigate
from haqmera.contracts.versioning import content_hash
from haqmera.ledger.engine import compute_ledger
from haqmera.reports.legal_pdf import _render_complaint_with_evidence, render_case_report, render_contract
from haqmera.schemas.diary import DiaryRecord, EmploymentTerms
from haqmera.schemas.rights import (
    Case,
    CaseEvent,
    Complaint,
    ComplaintApproval,
    ComplaintContent,
    ComplaintVersion,
    Contract,
    ContractInput,
    ContractVersion,
    EvidenceItem,
    IssueCategory,
)

OUT = Path(__file__).parent
DAY = date(2026, 10, 15)
AT = datetime(2026, 10, 15, 10, tzinfo=UTC)
SCOPE = {"user_id": "sample-worker", "employment_id": "sample-job"}
RECORD = {**SCOPE, "work_date": DAY, "created_at": AT, "updated_at": AT}
TERMS = EmploymentTerms(
    **SCOPE,
    terms_id="sample-terms",
    effective_from=DAY,
    arrangement="daily",
    rate_pkr="1200",
    created_at=AT,
)
RECORDS = [
    DiaryRecord(**RECORD, record_id="sample-attendance", kind="work_day", idempotency_key="sample-attendance"),
    DiaryRecord(
        **RECORD,
        record_id="sample-payment",
        kind="payment",
        amount_pkr="800.25",
        idempotency_key="sample-payment",
    ),
]
METADATA = EvidenceItem(
    user_id=SCOPE["user_id"],
    evidence_id="sample-receipt",
    category="salary_receipt",
    content_type="application/pdf",
    size_bytes=len(b"illustrative fixture"),
    sha256=sha256(b"illustrative fixture").hexdigest(),
    storage_path="evidence/sample-worker/sample-receipt",
    created_at=AT,
)
LEDGER = compute_ledger(
    *SCOPE.values(),
    DAY,
    DAY,
    terms=[TERMS],
    records=RECORDS,
    wage_entries=[],
    today=DAY,
)
INVESTIGATION = investigate(
    *SCOPE.values(),
    IssueCategory.UNPAID_WAGES,
    DAY,
    DAY,
    ledger=LEDGER,
    alerts=[],
    evidence=[METADATA],
    extractions=[],
    terms=[TERMS],
    profile=None,
    assessment=None,
    registry=None,
    user_account=None,
    today=DAY,
)


def generate(language):
    urdu = language == "ur"
    fields = ContractInput(
        worker_name="نمونہ کارکن" if urdu else "Sample Worker",
        employer_name="نمونہ ادارہ" if urdu else "Sample Workplace",
        job_title="سامان کی پیکنگ" if urdu else "Packing assistant",
        work_location="نمونہ گودام" if urdu else "Sample warehouse",
        pay_arrangement="daily",
        rate_pkr=TERMS.rate_pkr,
        payment_schedule="کام کے بعد روزانہ" if urdu else "After work each day",
        hours_per_day=8,
        days_per_week=5,
        start_date=DAY,
        duties=["سامان ترتیب سے رکھنا"] if urdu else ["Arrange items for packing"],
    )
    version = ContractVersion(
        version=1,
        fields=fields,
        language=language,
        created_at=AT,
        content_sha256=content_hash({"fields": fields.model_dump(mode="json"), "language": language}),
    )
    contract = Contract(
        **SCOPE,
        contract_id="sample-contract",
        current_version=1,
        versions=[version],
        created_at=AT,
        updated_at=AT,
    )
    (OUT / f"contract-{language}.pdf").write_bytes(render_contract(contract, version))

    content = ComplaintContent(
        language=language,
        worker_name=fields.worker_name,
        employer_name=fields.employer_name,
        issue=IssueCategory.UNPAID_WAGES,
        description="میرے ریکارڈ میں اس دن پوری مزدوری درج نہیں ہے۔"
        if urdu
        else "My records show a smaller payment than the agreed pay that day.",
        requested_resolution="براہ کرم میری اجرت کا حساب دیکھیں۔" if urdu else "Please review my pay for the day.",
        calculations=[fact for fact in INVESTIGATION.calculations if not fact.key.startswith("received_on:")],
        payment_history=[fact for fact in INVESTIGATION.calculations if fact.key.startswith("received_on:")],
        evidence_ids=INVESTIGATION.evidence_ids,
    )
    revision = ComplaintVersion(
        version=1,
        content=content,
        content_sha256=content_hash(content),
        created_at=AT,
        investigation_id=INVESTIGATION.investigation_id,
    )
    approval = ComplaintApproval(version=1, content_sha256=revision.content_sha256, approved_at=AT)
    complaint = Complaint(
        **SCOPE,
        complaint_id="sample-complaint",
        current_version=1,
        versions=[revision],
        status="approved",
        approval=approval,
        approvals_history=[approval],
        created_at=AT,
        updated_at=AT,
    )
    (OUT / f"complaint-{language}.pdf").write_bytes(
        _render_complaint_with_evidence(complaint, revision, authority=None, evidence=[METADATA])
    )

    case = Case(
        **SCOPE,
        case_id="sample-case",
        complaint_id=complaint.complaint_id,
        complaint_version=1,
        category=complaint.versions[0].content.issue,
        investigation_id=revision.investigation_id,
        created_at=AT,
        updated_at=AT,
    )
    event = CaseEvent(
        event_id="sample-note",
        user_id=case.user_id,
        case_id=case.case_id,
        kind="note_added",
        actor="user",
        detail_key="case_note",
        at=AT,
        note="میں رسید سنبھال کر رکھوں گا۔" if urdu else "I will keep the receipt.",
    )
    (OUT / f"case-{language}.pdf").write_bytes(render_case_report(case, [event], complaint, language=language))


if __name__ == "__main__":
    for locale in ("ur", "en"):
        generate(locale)
