"""Server-rendered employment drafts, complaints and case reports."""

from collections.abc import Iterable, Sequence
from datetime import datetime

from fpdf import FPDF

from haqmera.automation.copy3 import ALERT_COPY, pick
from haqmera.complaints.copy import copy as complaint_copy
from haqmera.contracts.copy import copy as contract_copy
from haqmera.contracts.versioning import select_version
from haqmera.core.localization import Locale
from haqmera.reports.pdf import _FONTS, _clean
from haqmera.runtime.errors import InvalidRequest, NotFound
from haqmera.schemas.common import Language
from haqmera.schemas.rights import (
    Authority,
    Case,
    CaseEvent,
    Complaint,
    ComplaintVersion,
    Contract,
    ContractVersion,
    EvidenceItem,
    Fact,
    VerificationStatus,
)

_LABELS = {
    "contract": ("ملازمت کا معاہدہ", "Employment contract"),
    "draft": ("مسودہ", "DRAFT"),
    "complaint": ("شکایت", "Complaint"),
    "case": ("کیس کی رپورٹ", "Case report"),
    "version": ("نسخہ", "Version"),
    "approval": ("کارکن کی منظوری", "Worker approval"),
    "current_approval": ("موجودہ منظوری درج ہے", "Current approval recorded"),
    "historical_approval": ("اس پرانے نسخے کی منظوری درج تھی", "Historical approval for this version"),
    "no_approval": ("منظوری درج نہیں", "Approval pending"),
    "status": ("حالت", "Status"),
    "worker_name": ("کارکن کا نام", "Worker name"),
    "worker_cnic_last4": ("شناختی کارڈ کے آخری چار ہندسے", "Last four CNIC digits"),
    "worker_phone": ("کارکن کا فون", "Worker phone"),
    "worker_contact": ("کارکن کا رابطہ", "Worker contact"),
    "employer_name": ("آجر کا نام", "Employer name"),
    "employer_address": ("آجر کا پتہ", "Employer address"),
    "job_title": ("عہدہ", "Job title"),
    "occupation": ("پیشہ", "Occupation"),
    "work_location": ("کام کی جگہ", "Work location"),
    "pay_arrangement": ("اجرت کی بنیاد", "Pay basis"),
    "rate_pkr": ("اجرت کی شرح (روپے)", "Pay rate (PKR)"),
    "payment_schedule": ("ادائیگی کا وقت", "Payment schedule"),
    "hours_per_day": ("یومیہ گھنٹے", "Hours per day"),
    "days_per_week": ("ہفتہ وار دن", "Days per week"),
    "duties": ("ذمہ داریاں", "Duties"),
    "leave_terms": ("چھٹی کی شرائط", "Leave terms"),
    "start_date": ("کام شروع ہونے کی تاریخ", "Start date"),
    "additional_terms": ("اضافی شرائط", "Additional terms"),
    "employment": ("ملازمت کی معلومات", "Employment details"),
    "employment_type": ("ملازمت کی قسم", "Employment type"),
    "daily_wage": ("یومیہ اجرت", "Daily wage"),
    "weekly_wage": ("ہفتہ وار اجرت", "Weekly wage"),
    "monthly_salary": ("ماہانہ تنخواہ", "Monthly salary"),
    "domestic_work": ("گھریلو کام", "Domestic work"),
    "contract_work": ("ٹھیکے پر کام", "Contract work"),
    "employment_start": ("ملازمت شروع ہونے کی تاریخ", "Employment start"),
    "province": ("صوبہ", "Province"),
    "punjab": ("پنجاب", "Punjab"),
    "sindh": ("سندھ", "Sindh"),
    "khyber_pakhtunkhwa": ("خیبر پختونخوا", "Khyber Pakhtunkhwa"),
    "balochistan": ("بلوچستان", "Balochistan"),
    "islamabad_capital_territory": ("اسلام آباد", "Islamabad Capital Territory"),
    "gilgit_baltistan": ("گلگت بلتستان", "Gilgit-Baltistan"),
    "azad_jammu_kashmir": ("آزاد جموں و کشمیر", "Azad Jammu and Kashmir"),
    "district": ("ضلع", "District"),
    "dates": ("متعلقہ تاریخیں", "Relevant dates"),
    "period_start": ("مدت کا آغاز", "Period start"),
    "period_end": ("مدت کا اختتام", "Period end"),
    "payment_date": ("ادائیگی کی تاریخ", "Payment date"),
    "relevant_date": ("متعلقہ تاریخ", "Relevant date"),
    "salary_period_from": ("تنخواہ کی مدت کا آغاز", "Salary period start"),
    "salary_period_to": ("تنخواہ کی مدت کا اختتام", "Salary period end"),
    "calculations": ("حساب کی تفصیل (روپے)", "Calculation breakdown (PKR)"),
    "expected_pkr": ("طے شدہ اجرت", "Expected pay"),
    "received_pkr": ("وصول شدہ اجرت", "Received pay"),
    "recorded_received_pkr": ("ریکارڈ میں درج وصولی", "Recorded receipts"),
    "advances_pkr": ("پیشگی رقم", "Advances"),
    "deductions_pkr": ("کٹوتیاں", "Deductions"),
    "authorized_deductions_applied_pkr": ("حساب میں منظور شدہ کٹوتیاں", "Authorized deductions applied"),
    "advances_applied_pkr": ("حساب میں شامل پیشگی رقم", "Advances applied"),
    "unexplained_deductions_pkr": ("بغیر وضاحت کی کٹوتیاں", "Unexplained deductions"),
    "outstanding_pkr": ("بقایا اجرت", "Outstanding pay"),
    "regular_on": ("معمول کے کام کی اجرت", "Regular pay for the day"),
    "overtime_on": ("اضافی گھنٹوں کی اجرت", "Overtime pay for the day"),
    "agreed_arrangement": ("اجرت کی طے شدہ بنیاد", "Agreed pay basis"),
    "agreed_rate_pkr": ("طے شدہ اجرت کی شرح", "Agreed pay rate (PKR)"),
    "agreed_standard_hours_per_day": ("روزانہ طے شدہ گھنٹے", "Agreed hours per day"),
    "agreed_hours_per_day": ("روزانہ طے شدہ گھنٹے", "Agreed hours per day"),
    "agreed_working_days_per_week": ("ہفتہ وار طے شدہ دن", "Agreed workdays per week"),
    "agreed_working_days_per_month": ("ماہانہ طے شدہ دن", "Agreed workdays per month"),
    "agreed_overtime_multiplier": ("اضافی گھنٹوں کی طے شدہ شرح", "Agreed overtime multiplier"),
    "received_on": ("مختص وصولی", "Allocated payment"),
    "expected_on": ("یومیہ طے شدہ اجرت", "Expected pay for the day"),
    "payment_amount": ("دستاویز میں ادائیگی کی رقم", "Document payment amount"),
    "transaction_reference": ("لین دین کا حوالہ", "Transaction reference"),
    "payment_history": ("ادائیگیوں کا ریکارڈ", "Payment history"),
    "evidence": ("منسلک ثبوت", "Evidence list"),
    "complaint_attachments": ("شکایت کے منسلک ثبوت", "Complaint attachments"),
    "case_attachments": ("کیس کے منسلک ثبوت", "Case attachments"),
    "available": ("تفصیل دستیاب ہے", "Metadata available"),
    "not_available": ("تفصیل دستیاب نہیں", "Metadata unavailable"),
    "salary_receipt": ("تنخواہ کی رسید", "Salary receipt"),
    "bank_transfer": ("بینک منتقلی", "Bank transfer"),
    "employment_contract": ("ملازمت کا معاہدہ یا مسودہ", "Employment contract or draft"),
    "conversation": ("گفتگو", "Conversation"),
    "photo": ("تصویر", "Photo"),
    "audio_statement": ("آڈیو بیان", "Audio statement"),
    "document": ("دستاویز", "Document"),
    "other": ("دیگر", "Other"),
    "document_type": ("دستاویز کی قسم", "Document type"),
    "statement": ("دستاویز میں بیان", "Document statement"),
    "employment_detail": ("دستاویز میں ملازمت کی تفصیل", "Employment detail in document"),
    "legal": ("قانونی حوالے", "Legal references"),
    "verified": ("ماخذ کی تصدیق درج ہے", "Source verified"),
    "effective": ("نافذ ہونے کی تاریخ", "Effective date"),
    "checked": ("تصدیق کی تاریخ", "Last verified"),
    "authority": ("تجویز کردہ ادارہ", "Suggested authority"),
    "user_reported": ("کارکن کی فراہم کردہ معلومات", "Worker-reported"),
    "system_calculated": ("ریکارڈ سے حساب", "System-calculated"),
    "document_extracted": ("دستاویز سے درج، کارکن نے جانچا", "Document-extracted, reviewed by worker"),
    "legally_sourced": ("قانونی ماخذ سے", "Legally sourced"),
    "not_confirmed": ("تصدیق زیرِ غور", "Unconfirmed"),
    "record_ids": ("ریکارڈ کے حوالے", "Record references"),
    "evidence_ids": ("ثبوت کے حوالے", "Evidence references"),
    "external_status": ("بیرونی کارروائی کی درج شدہ حالت", "Recorded external status"),
    "internal_status": ("اندرونی کیس کی حالت", "Internal case status"),
    "external_source": ("بیرونی اپ ڈیٹ کا ماخذ", "Source of external update"),
    "official_reference": ("سرکاری حوالہ، درج شدہ", "Official reference as recorded"),
    "timeline": ("واقعات", "Timeline"),
    "case_timeline": ("کیس کے واقعات", "Case timeline"),
    "complaint_version_changed": ("شکایت کا نیا ورژن", "Complaint version changed"),
    "complaint_version": ("شکایت کا ورژن", "Complaint version"),
    "previous_version": ("پچھلا ورژن", "Previous version"),
    "evidence_id": ("ثبوت کی شناخت", "Evidence ID"),
    "authority_id": ("ادارے کی شناخت", "Authority ID"),
    "action": ("کارروائی", "Action"),
    "date": ("تاریخ", "Date"),
    "source": ("ذریعہ", "Source"),
    "portal_opened": ("پورٹل کھولا گیا", "Portal opened"),
    "handoff_attempted": ("شکایت دینے کی کوشش کی گئی", "Handoff attempted"),
    "submission_confirmed_by_user": ("کارکن نے جمع کرانے کی تصدیق کی", "Submission confirmed by the worker"),
    "open": ("کھلا", "Open"),
    "awaiting_user": ("کارکن کا انتظار", "Awaiting worker"),
    "waiting_authority": ("متعلقہ ادارے کا انتظار", "Awaiting authority"),
    "resolved": ("حل درج ہے", "Resolved"),
    "closed": ("بند", "Closed"),
    "submission_confirmed": ("جمع کرانے کی تصدیق درج ہے", "Submission confirmation recorded"),
    "reference_received": ("سرکاری حوالہ درج ہے", "Official reference recorded"),
    "under_review": ("جائزہ جاری ہونے کا اندراج", "Review recorded"),
    "not_submitted": ("جمع کرانے کا اندراج نہیں", "No submission recorded"),
    "user": ("کارکن", "Worker"),
    "system": ("سسٹم", "System"),
    "none": ("کوئی اندراج نہیں", "No entry"),
    "integration": ("مجاز انضمام", "Authorized integration"),
    "next_follow_up": ("اگلی پیروی", "Next follow-up"),
    "created": ("کیس بنایا گیا", "Case created"),
    "evidence_attached": ("ثبوت منسلک کیا گیا", "Evidence attached"),
    "note_added": ("نوٹ درج ہوا", "Note added"),
    "status_changed": ("حالت کی تبدیلی درج ہوئی", "Status change recorded"),
    "external_status_recorded": ("بیرونی حالت درج ہوئی", "External status recorded"),
    "reference_recorded": ("حوالہ درج ہوا", "Reference recorded"),
    "follow_up_scheduled": ("پیروی کی تاریخ درج ہوئی", "Follow-up scheduled"),
    "report_generated": ("رپورٹ تیار ہوئی", "Report generated"),
    "handoff": ("حوالگی درج ہوئی", "Handoff recorded"),
}


class _LegalFPDF(FPDF):
    def header(self) -> None:
        self.seed_font()

    def seed_font(self) -> None:
        # Establish the base font outside the mixed-script cell's graphics state.
        # fpdf2 can otherwise lose the font when the first RTL line starts with a Latin fallback.
        self.cell(w=0, h=0, text=" ", new_x="LMARGIN", new_y="TOP")


class _Document:
    def __init__(self, language: str, title: str, created_at: datetime) -> None:
        if language not in {"ur", "en"}:
            raise InvalidRequest()
        self.language = language
        self.rtl = language == "ur"
        self.pdf = _LegalFPDF()
        self.pdf.set_margins(17, 16, 17)
        self.pdf.set_auto_page_break(True, margin=18)
        self.pdf.add_font("Noto Sans", fname=_FONTS / "NotoSans-Regular.ttf")
        self.pdf.add_font("Nastaliq", fname=_FONTS / "NotoNastaliqUrdu-Regular.ttf")
        self.pdf.set_fallback_fonts(["Noto Sans" if self.rtl else "Nastaliq"])
        self.pdf.set_creation_date(created_at)
        self.pdf.set_title(f"HaqMera | {self.label(title)}")
        self.pdf.set_font("Nastaliq" if self.rtl else "Noto Sans", size=10)
        self.pdf.add_page()

    def label(self, key: str) -> str:
        return _LABELS.get(key, (key.replace("_", " "), key.replace("_", " ")))[int(not self.rtl)]

    def write(self, value: str, *, heading: bool = False, latin: bool = False, size: int | None = None) -> None:
        rtl = self.rtl and not latin
        self.pdf.set_font("Nastaliq" if rtl else "Noto Sans", size=size or (16 if heading else 10))
        self.pdf.set_text_color(*((18, 92, 86) if heading else (35, 45, 53)))
        self.pdf.set_text_shaping(True, direction="rtl" if rtl else "ltr")
        self.pdf.seed_font()
        for line in value.splitlines() or [""]:
            self.pdf.multi_cell(
                0,
                10 if heading else 9 if rtl else 6,
                _clean(line),
                align="R" if self.rtl else "L",
                new_x="LMARGIN",
                new_y="NEXT",
            )

    def section(self, name: str) -> None:
        if self.pdf.will_page_break(26):
            self.pdf.add_page()
        self.pdf.ln(3)
        self.write(self.label(name), heading=True)

    def field(self, label: str, value: object, *, source: str | None = None) -> None:
        suffix = f" [{source}]" if source else ""
        self.write(f"{label}  •  {value}{suffix}")

    def fact(self, fact: Fact) -> None:
        key, _, detail = fact.key.partition(":")
        alert = ALERT_COPY.get(key.removeprefix("alert_")) if key.startswith("alert_") else None
        label = pick(alert[0], Locale(Language(self.language))) if alert else self.label(key)
        if detail:
            label = f"{label} {detail}"
        source = self.label(fact.provenance)
        if not fact.confirmed and fact.provenance != "user_reported":
            source = f"{source} / {self.label('not_confirmed')}"
        value = fact.value
        if key in {"pay_arrangement", "agreed_arrangement"} and value in {
            "daily",
            "hourly",
            "weekly",
            "monthly",
            "piece_rate",
        }:
            value = contract_copy(self.language, value)
        elif key == "employment_type" and value == "contract":
            value = self.label("contract_work")
        elif key == "employment_type" and value == "piece_rate":
            value = contract_copy(self.language, value)
        elif key in {"province", "employment_type", "document_type"} and value in _LABELS:
            value = self.label(value)
        self.field(label, value, source=source)
        for key, identifiers in (("record_ids", fact.record_ids), ("evidence_ids", fact.evidence_ids)):
            if identifiers:
                self.field(self.label(key), ", ".join(identifiers))

    def facts(self, name: str, rows: Iterable[Fact]) -> None:
        rows = list(rows)
        if rows:
            self.section(name)
            for fact in rows:
                self.fact(fact)

    def finish(self) -> bytes:
        return bytes(self.pdf.output())


def render_contract(contract: Contract, version: ContractVersion) -> bytes:
    """Render an unsigned draft with a stable creation timestamp and byte encoding."""
    doc = _Document(version.language, "contract", version.created_at)
    doc.write(doc.label("draft"), heading=True, size=28)
    if doc.rtl:
        doc.write("DRAFT", heading=True, latin=True, size=17)
    doc.write(doc.label("contract"), heading=True, size=20)
    doc.write(contract_copy(version.language, "draft_notice"))
    doc.field(doc.label("version"), f"{version.version}  •  {version.content_sha256[:12]}")
    fields = version.fields.model_dump()
    fields["rate_pkr"] = format(version.fields.rate_pkr, ",.2f")
    fields["pay_arrangement"] = contract_copy(version.language, version.fields.pay_arrangement)
    for key, value in fields.items():
        if isinstance(value, list) and value:
            doc.section(key)
            for entry in value:
                doc.write(entry)
        elif value is not None and not isinstance(value, list):
            doc.field(doc.label(key), value)
    if contract.status == "archived":
        doc.write("محفوظ شدہ مسودہ" if doc.rtl else "Archived draft")
    return doc.finish()


def _approval(doc: _Document, complaint: Complaint, version: ComplaintVersion) -> None:
    from haqmera.complaints.service import matching_approval

    approval = matching_approval(complaint, version)
    label = "current_approval" if approval else "no_approval"
    if approval is None:
        approval = next(
            (
                item
                for item in complaint.approvals_history
                if item.version == version.version and item.content_sha256 == version.content_sha256
            ),
            None,
        )
        if approval:
            label = "historical_approval"
    doc.field(doc.label("approval"), doc.label(label))
    if approval is not None:
        doc.write(approval.approved_at.isoformat(), latin=True)


def _complaint_body(
    doc: _Document,
    complaint: Complaint,
    version: ComplaintVersion,
    authority: Authority | None,
    evidence: Sequence[EvidenceItem],
    *,
    evidence_section: str = "evidence",
) -> None:
    from haqmera.complaints.service import matching_approval

    content = version.content
    source = doc.label("user_reported")
    language = doc.language
    doc.field(doc.label("version"), f"{version.version}  •  {version.content_sha256[:12]}")
    if version.version == (complaint.tracked_version or complaint.current_version):
        doc.field(doc.label("status"), complaint_copy(language, complaint.status))
    elif version.version == complaint.current_version:
        status = "approved" if matching_approval(complaint, version) else "awaiting_review"
        doc.field(doc.label("status"), complaint_copy(language, status))
    _approval(doc, complaint, version)
    for key in ("worker_name", "worker_contact", "employer_name", "employer_address"):
        value = getattr(content, key)
        if value:
            doc.field(doc.label(key), value, source=source)
    doc.field(complaint_copy(language, "issue"), complaint_copy(language, content.issue), source=source)
    if content.description:
        doc.write(f"{complaint_copy(language, 'account')} [{source}]", heading=True)
        doc.write(f"«{content.description}»")
    doc.facts("employment", content.employment_summary)
    doc.facts("dates", content.relevant_dates)
    doc.facts("calculations", content.calculations)
    doc.facts("payment_history", content.payment_history)
    _attachment_section(doc, evidence_section, content.evidence_ids, evidence, complaint.user_id)
    legal = [
        c
        for c in content.legal_references
        if c.verification_status == VerificationStatus.VERIFIED
        and c.official_url is not None
        and c.last_verified is not None
    ]
    if legal:
        doc.section("legal")
        for citation in legal:
            doc.field(
                citation.title, citation.section_ref or citation.jurisdiction, source=doc.label("legally_sourced")
            )
            doc.write(f"{doc.label('verified')}  •  {citation.jurisdiction}")
            if citation.effective_date:
                doc.field(doc.label("effective"), citation.effective_date)
            doc.field(doc.label("checked"), citation.last_verified)
            doc.write(str(citation.official_url), latin=True)
    if (
        authority is not None
        and authority.authority_id == content.authority_id
        and authority.verification_status == VerificationStatus.VERIFIED
        and authority.source_url is not None
        and authority.last_verified is not None
    ):
        doc.field(
            doc.label("authority"),
            (authority.name_ur or authority.name) if doc.rtl else authority.name,
            source=doc.label("legally_sourced"),
        )
        doc.field(doc.label("checked"), authority.last_verified)
    if content.requested_resolution:
        doc.write(f"{complaint_copy(language, 'resolution')} [{source}]", heading=True)
        doc.write(content.requested_resolution)


def _render_complaint_with_evidence(
    complaint: Complaint, version: ComplaintVersion, *, authority: Authority | None, evidence: Sequence[EvidenceItem]
) -> bytes:
    doc = _Document(version.content.language, "complaint", version.created_at)
    doc.write(doc.label("complaint"), heading=True, size=23)
    _complaint_body(doc, complaint, version, authority, evidence)
    doc.write(complaint_copy(doc.language, "disclaimer"))
    return doc.finish()


def render_complaint(complaint: Complaint, version: ComplaintVersion, *, authority: Authority | None) -> bytes:
    return _render_complaint_with_evidence(complaint, version, authority=authority, evidence=())


def _attachment_section(
    doc: _Document, section: str, identifiers: Sequence[str], evidence: Sequence[EvidenceItem], user_id: str
) -> None:
    if not identifiers and section == "evidence":
        return
    doc.section(section)
    supplied = {
        item.evidence_id: item
        for item in evidence
        if item.user_id == user_id and item.status == "active" and item.scan_status != "infected"
    }
    if not identifiers:
        doc.write(doc.label("none"))
    for identifier in identifiers:
        item = supplied.get(identifier)
        if item is None:
            doc.field(identifier, doc.label("not_available"))
        else:
            doc.field(
                identifier,
                f"{doc.label(item.category)}  •  {doc.label('available')}  •  SHA-256 {item.sha256[:12]}",
            )


def render_case_report(
    case: Case,
    events: Sequence[CaseEvent],
    complaint: Complaint,
    *,
    language: str,
    evidence: Sequence[EvidenceItem] = (),
) -> bytes:
    if case.user_id != complaint.user_id or case.complaint_id != complaint.complaint_id:
        raise NotFound()
    version = select_version(complaint.versions, complaint.current_version, case.complaint_version)
    doc = _Document(language, "case", case.created_at)
    doc.write(doc.label("case"), heading=True, size=23)
    doc.write(case.case_id, latin=True)
    doc.field(doc.label("internal_status"), doc.label(case.internal_status))
    doc.field(doc.label("external_status"), doc.label(case.external_status))
    doc.field(doc.label("external_source"), doc.label(case.external_status_source))
    if case.official_reference:
        doc.field(doc.label("official_reference"), case.official_reference)
    if case.next_follow_up:
        doc.field(doc.label("next_follow_up"), case.next_follow_up)
    if case.resolution:
        doc.field(complaint_copy(language, "resolution"), case.resolution)
    doc.section("complaint")
    _complaint_body(doc, complaint, version, None, evidence, evidence_section="complaint_attachments")
    _attachment_section(
        doc,
        "case_attachments",
        [identifier for identifier in case.evidence_ids if identifier not in version.content.evidence_ids],
        evidence,
        case.user_id,
    )
    timeline = sorted(
        (event for event in events if (event.user_id, event.case_id) == (case.user_id, case.case_id)),
        key=lambda event: (event.at, event.event_id),
    )
    if timeline:
        doc.section("case_timeline")
        for event in timeline:
            doc.write(f"{doc.label(event.kind)} [{doc.label(event.actor)}]")
            doc.write(event.at.isoformat(), latin=True)
            if event.complaint_version is not None:
                doc.field(doc.label("complaint_version"), event.complaint_version)
            for key, value in sorted(event.params.items()):
                doc.field(doc.label(key), doc.label(value) if key in {"action", "status", "source"} else value)
            if event.note:
                doc.write(event.note)
    doc.write(complaint_copy(language, "disclaimer"))
    return doc.finish()
