"""Localized, self-contained PDF statements using the vendored fonts."""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from pathlib import Path
from unicodedata import category

from fpdf import FPDF
from fpdf.fonts import FontFace

from haqmera.automation.copy3 import render_alert
from haqmera.core.localization import LOCALE_KEYS, Locale
from haqmera.schemas.common import Language, utcnow
from haqmera.schemas.diary import Alert, AlertView, DiaryRecord, LedgerResult, ReportKind

_FONTS = Path(__file__).with_name("fonts")
_TITLES = {
    ReportKind.DAILY_STATEMENT: ("روزانہ حساب", "Rozana hisaab", "روز دا حساب", "Daily statement"),
    ReportKind.WEEKLY_WAGES: ("ہفتہ وار اجرت", "Haftay ki ujrat", "ہفتے دی مزدوری", "Weekly wages"),
    ReportKind.MONTHLY_EARNINGS: ("ماہانہ آمدنی", "Mahinay ki kamai", "مہینے دی کمائی", "Monthly earnings"),
    ReportKind.ATTENDANCE: ("حاضری", "Hazri", "حاضری", "Attendance statement"),
    ReportKind.OUTSTANDING: ("بقایا اجرت", "Baqaya ujrat", "باقی مزدوری", "Outstanding wages"),
    ReportKind.DISCREPANCIES: ("اجرت کا فرق", "Ujrat ka farq", "مزدوری دا فرق", "Wage discrepancies"),
}
_COPY = {
    "period": ("مدت", "Muddat", "مدت", "Period"),
    "details": (
        "کارکن کی منظور شدہ معلومات",
        "Karkun ki manzoor shuda maloomat",
        "کامی دی منّی ہوئی جانکاری",
        "Worker-approved details",
    ),
    "worker": ("کارکن", "Karkun", "کامی", "Worker"),
    "job": ("ملازمت کا حوالہ", "Kaam ka hawala", "کم دا حوالہ", "Job reference"),
    "expected": ("طے شدہ اجرت", "Tay shuda ujrat", "طے ہوئی مزدوری", "Expected"),
    "received": ("وصول شدہ", "Wasool shuda", "ملے پیسے", "Received"),
    "outstanding": ("بقایا", "Baqaya", "باقی", "Outstanding"),
    "advances": ("پیشگی رقم", "Paishgi raqam", "اگاؤ رقم", "Advances"),
    "applied": ("حساب میں شامل پیشگی رقم", "Hisaab mein shamil paishgi", "حساب وچ شامل اگاؤ", "Advances applied"),
    "deductions": ("کٹوتیاں", "Katotiyan", "کٹوتیاں", "Deductions"),
    "authorized": ("منظور شدہ کٹوتی", "Manzoor shuda katoti", "منّی ہوئی کٹوتی", "Authorized deductions applied"),
    "breakdown": ("حساب کی تفصیل", "Hisaab ki tafseel", "حساب دی تفصیل", "Calculation breakdown"),
    "by_day": ("روزانہ تفصیل", "Rozana tafseel", "ہر دن دی تفصیل", "Daily breakdown"),
    "date": ("تاریخ", "Tareekh", "تریخ", "Date"),
    "attendance": ("حاضری", "Hazri", "حاضری", "Attendance"),
    "hours": ("گھنٹے", "Ghantay", "گھنٹے", "Hours"),
    "overtime": ("اضافی گھنٹے", "Izafi ghantay", "ودھ گھنٹے", "Overtime"),
    "worked": ("کام کیا", "Kaam kiya", "کم کیتا", "Worked"),
    "off": ("کام نہیں کیا", "Kaam nahin kiya", "کم نئیں کیتا", "Off"),
    "unknown": ("درج نہیں", "Darj nahin", "درج نئیں", "Unrecorded"),
    "daily": ("طے شدہ یومیہ اجرت", "Tay shuda rozana ujrat", "طے ہوئی دیہاڑی", "Agreed daily rate"),
    "hourly": ("طے شدہ فی گھنٹہ اجرت", "Tay shuda fi ghanta ujrat", "طے ہوئی فی گھنٹہ مزدوری", "Agreed hourly rate"),
    "weekly": ("طے شدہ ہفتہ وار اجرت", "Tay shuda haftawar ujrat", "طے ہوئی ہفتے دی مزدوری", "Agreed weekly pay"),
    "monthly": ("طے شدہ ماہانہ اجرت", "Tay shuda mahana ujrat", "طے ہوئی مہینے دی مزدوری", "Agreed monthly pay"),
    "overtime_pay": ("اضافی گھنٹوں کی اجرت", "Izafi ghanton ki ujrat", "ودھ گھنٹیاں دی مزدوری", "Overtime pay"),
    "terms": (
        "ملازمت کی طے شدہ شرائط درج کریں۔",
        "Mulazmat ki tay shuda sharaait darj karein.",
        "کم دیاں طے ہوئیاں شرطاں لکھو۔",
        "Agreed employment terms are needed.",
    ),
    "hours_worked": (
        "کام کے کل گھنٹے درج کریں۔",
        "Kaam ke kul ghantay darj karein.",
        "کم دے کل گھنٹے لکھو۔",
        "Record total hours worked.",
    ),
    "overtime_exceeds_total": (
        "اضافی گھنٹے کل گھنٹوں سے زیادہ ہیں۔ دونوں چیک کریں۔",
        "Izafi ghantay kul ghanton se zyada hain. Donon dekh lein.",
        "ودھ گھنٹے کل گھنٹیاں توں زیادہ نیں۔ دوویں ویکھ لو۔",
        "Overtime exceeds total hours. Review both records.",
    ),
    "working_days_per_week": (
        "ہفتے کے طے شدہ کام کے دن درج کریں۔",
        "Haftay ke tay shuda kaam ke din darj karein.",
        "ہفتے دے طے ہوئے کم دے دن لکھو۔",
        "Record the agreed working days per week.",
    ),
    "working_days_per_month": (
        "مہینے کے طے شدہ کام کے دن درج کریں۔",
        "Mahinay ke tay shuda kaam ke din darj karein.",
        "مہینے دے طے ہوئے کم دے دن لکھو۔",
        "Record the agreed working days per month.",
    ),
    "standard_hours_per_day": (
        "روز کے طے شدہ کام کے گھنٹے درج کریں۔",
        "Roz ke tay shuda kaam ke ghantay darj karein.",
        "روز دے طے ہوئے کم دے گھنٹے لکھو۔",
        "Record the agreed standard hours per day.",
    ),
    "overtime_multiplier": (
        "اضافی گھنٹوں کی طے شدہ شرح درج کریں۔",
        "Izafi ghanton ki tay shuda sharah darj karein.",
        "ودھ گھنٹیاں دی طے ہوئی شرح لکھو۔",
        "Record the agreed overtime multiplier.",
    ),
    "piece_rate_unsupported": (
        "فی یونٹ اجرت کا حساب یہاں دستیاب نہیں۔",
        "Fi unit ujrat ka hisaab yahan dastiyab nahin.",
        "فی یونٹ مزدوری دا حساب ایتھے نئیں لبھدا۔",
        "Piece-rate calculation is unavailable.",
    ),
    "attendance_gap": (
        "اس مدت کے کام کے دن درج کریں۔",
        "Is muddat ke kaam ke din darj karein.",
        "ایس مدت دے کم دے دن لکھو۔",
        "Record attendance for this period.",
    ),
    "possible_duplicate": (
        "ایک جیسی ادائیگیاں درج ہیں۔ تصدیق کے لیے انہیں دیکھیں۔",
        "Aik jaisi adaigiyan darj hain. Tasdeeq ke liye inhein dekhein.",
        "اکّو جہیاں ادائیگیاں لکھی ہوئیاں نیں۔ تصدیق لئی ویکھ لو۔",
        "Review the matching payments to confirm whether they are separate receipts.",
    ),
    "payment_coverage": (
        "یہ ادائیگی کن دنوں کے لیے ہے؟ ڈائری میں درج کریں۔",
        "Yeh adaigi kin dinon ke liye hai? Diary mein darj karein.",
        "ایہ ادائیگی کیہڑے دناں لئی اے؟ ڈائری وچ لکھو۔",
        "Record the work dates covered by this payment.",
    ),
    "incomplete": (
        "کچھ معلومات نامکمل ہیں۔ خالی رقم کو صفر نہ سمجھیں۔",
        "Kuch maloomat namukammal hain. Khali raqam ko sifr na samjhein.",
        "کجھ جانکاری ادھوری اے۔ خالی رقم نوں صفر نہ سمجھو۔",
        "Some inputs are missing. A dash marks an unknown amount.",
    ),
    "references": ("ریکارڈ کے حوالے", "Record ke hawalay", "ریکارڈاں دے حوالے", "Record references"),
    "findings": ("جائزے کے نتائج", "Jaizay ke nataij", "پڑتال دے نتیجے", "Findings"),
    "empty": (
        "اس مدت کا کوئی ریکارڈ نہیں۔",
        "Is muddat ka koi record nahin.",
        "ایس مدت دا کوئی ریکارڈ نئیں۔",
        "No records for this period.",
    ),
    "worker_recorded": (
        "کارکن کا اندراج اور منسلک دستاویزات",
        "Karkun ka indraj aur saath lagi dastawez",
        "کامی دی لکھی تے نال لائی جانکاری",
        "Worker-recorded entries and attachments",
    ),
    "verified": (
        "آزادانہ تصدیق شدہ ثبوت",
        "Azadana tasdeeq shuda saboot",
        "آزادانہ تصدیق ہویا ثبوت",
        "Independently verified evidence",
    ),
    "no_verified": (
        "اس رپورٹ میں کوئی آزادانہ تصدیق درج نہیں۔",
        "Is report mein kisi azadana tasdeeq ka indraj nahin.",
        "ایس رپورٹ وچ کوئی آزادانہ تصدیق درج نئیں۔",
        "No independent verification is recorded.",
    ),
    "created": ("تیار کرنے کا وقت", "Tayyar karnay ka waqt", "تیار کرن دا ویلا", "Generated at"),
    "disclaimer": (
        "یہ حساب ملازمت کی طے شدہ شرائط پر مبنی ہے۔ اسے قانونی فیصلہ نہ سمجھیں۔",
        "Yeh hisaab tay shuda mulazmat ki sharaait par mabni hai. Isay qanooni faisla na samjhein.",
        "ایہ حساب کم دیاں طے ہوئیاں شرطاں تے اے۔ اینوں قانونی فیصلہ نہ سمجھو۔",
        "This statement is a contractual calculation for review. It carries no legal finding.",
    ),
}


def _clean(value: str) -> str:
    return "".join(
        " " if character.isspace() else character
        for character in value
        if character.isspace() or not category(character).startswith("C") or character in "\u200c\u200d"
    )


def _amount(value: Decimal | None) -> str:
    return "—" if value is None else f"{value:,.2f}"


def render_report(
    kind: ReportKind,
    language: Language | str | Locale,
    worker_name: str | None,
    period: tuple[date, date],
    ledger: LedgerResult,
    records: Sequence[DiaryRecord],
    alerts: Sequence[Alert],
) -> bytes:
    """Generate a download from confirmed records and typed ledger output."""
    key = language.key if isinstance(language, Locale) else language
    index = LOCALE_KEYS.index(key)
    rtl = key in {"ur", "pa"}
    align = "R" if rtl else "L"
    start, end = period
    pdf = FPDF()
    pdf.set_margins(17, 16, 17)
    pdf.set_auto_page_break(True, margin=18)
    pdf.add_font("Noto Sans", fname=_FONTS / "NotoSans-Regular.ttf")
    pdf.add_font("Nastaliq", fname=_FONTS / "NotoNastaliqUrdu-Regular.ttf")
    pdf.set_fallback_fonts(["Noto Sans" if rtl else "Nastaliq"])
    pdf.set_text_shaping(True, direction="rtl" if rtl else "ltr")
    pdf.set_title(f"HaqMera | {_TITLES[kind][index]}")
    pdf.add_page()

    def tr(key: str) -> str:
        return _COPY[key][index]

    def write(value: str, *, heading: bool = False, latin: bool = False, size: int | None = None) -> None:
        pdf.set_font("Nastaliq" if rtl and not latin else "Noto Sans", size=size or (15 if heading else 10))
        pdf.set_text_color(*((18, 92, 86) if heading else (35, 45, 53)))
        pdf.set_text_shaping(True, direction="rtl" if rtl and not latin else "ltr")
        pdf.multi_cell(
            0,
            9 if heading else 8 if rtl and not latin else 6,
            _clean(value),
            align=align,
            new_x="LMARGIN",
            new_y="NEXT",
        )

    def section(label: str) -> None:
        if pdf.will_page_break(18):
            pdf.add_page()
        pdf.ln(2)
        write(tr(label), heading=True)

    write("HAQMERA / HAQDIARY", latin=True, size=10)
    write(_TITLES[kind][index], heading=True, size=23)
    write(tr("period"), heading=True)
    write(f"{start.isoformat()}  /  {end.isoformat()}", latin=True)
    section("details")
    if worker_name:
        # fpdf2 logs the literal characters it cannot render.
        display_name = "".join(
            character if any(ord(character) in font.cmap for font in pdf.fonts.values()) else "?"
            for character in _clean(worker_name)
        )
        write(f"{tr('worker')}  •  {display_name}")
    write(f"{tr('job')}  •  {ledger.employment_id}")
    section("breakdown")

    totals = [
        ("expected", ledger.expected_pkr),
        ("received", ledger.received_pkr),
        ("outstanding", ledger.outstanding_pkr),
        ("advances", ledger.advances_pkr),
        ("applied", ledger.advances_applied_pkr),
        ("deductions", ledger.deductions_pkr),
        ("authorized", ledger.authorized_deductions_applied_pkr),
    ]
    if kind == ReportKind.OUTSTANDING:
        totals = [totals[2], *totals[:2], *totals[3:]]
    for label, amount in totals:
        write(f"{tr(label)}  •  {_amount(amount)} PKR")
    if ledger.missing_inputs:
        write(tr("incomplete"))
        for item in ledger.missing_inputs:
            label, _, source_date = item.partition(":")
            label = {"attendance": "attendance_gap", "contractual_terms": "terms"}.get(label, label)
            if label in _COPY:
                write(f"{tr(label)} {source_date}".strip(), size=9)

    section("by_day")
    pdf.set_font("Nastaliq" if rtl else "Noto Sans", size=10)
    pdf.set_text_shaping(True, direction="rtl" if rtl else "ltr")
    columns = ["date", "attendance", "hours", "overtime", "expected", "received"]
    with pdf.table(
        borders_layout="HORIZONTAL_LINES",
        cell_fill_color=(243, 247, 246),
        cell_fill_mode="ROWS",
        headings_style=FontFace(fill_color=(221, 239, 234), color=(18, 78, 73)),
        padding=(2, 1),
        line_height=7,
        text_align="CENTER",
    ) as table:
        labels = [tr(column) for column in columns]
        table.row(labels[::-1] if rtl else labels)
        for day in ledger.days:
            attendance = "worked" if day.worked is True else "off" if day.worked is False else "unknown"
            row = [
                day.work_date.isoformat(),
                tr(attendance),
                str(day.hours) if day.hours is not None else "—",
                str(day.overtime_hours) if day.overtime_hours is not None else "—",
                _amount(day.expected_pkr),
                _amount(day.received_pkr),
            ]
            table.row(row[::-1] if rtl else row)

    for day in ledger.days:
        calculation = day.calculation
        if calculation is None:
            continue
        rate = _amount(calculation.rate_pkr)
        write(f"{day.work_date}  •  {tr(calculation.arrangement)}  {rate} PKR", size=9)
        if calculation.divisor is not None:
            write(f"{rate} ÷ {calculation.divisor} ≈ {_amount(calculation.regular_pkr)}", latin=True, size=9)
        elif calculation.arrangement == "hourly":
            write(f"{rate} × {day.regular_hours} = {_amount(calculation.regular_pkr)}", latin=True, size=9)
        if day.overtime_hours and calculation.overtime_multiplier is not None:
            basis = rate
            if calculation.arrangement != "hourly":
                if calculation.divisor is not None:
                    basis += f" ÷ {calculation.divisor}"
                basis = f"({basis} ÷ {calculation.standard_hours})"
            write(tr("overtime_pay"), size=9)
            write(
                f"{day.overtime_hours} × {basis} × {calculation.overtime_multiplier}"
                f" ≈ {_amount(calculation.overtime_pkr)}",
                latin=True,
                size=9,
            )
    if ledger.outstanding_pkr is not None:
        write(tr("outstanding"), size=9)
        write(
            f"{_amount(ledger.expected_pkr)} − {_amount(ledger.received_pkr)}"
            f" − {_amount(ledger.authorized_deductions_applied_pkr)} − {_amount(ledger.advances_applied_pkr)}"
            f" → {_amount(ledger.outstanding_pkr)} PKR",
            latin=True,
            size=9,
        )
    if alerts or ledger.findings:
        section("findings")
        for finding in ledger.findings:
            write(f"{finding.date}  •  {tr(finding.kind)}")
            if finding.amount_pkr is not None:
                write(f"{_amount(finding.amount_pkr)} PKR", latin=True, size=9)
            for identifier in finding.record_ids:
                write(identifier, latin=True, size=8)
        for alert in alerts:
            write(alert.message if isinstance(alert, AlertView) else render_alert(alert, key).message)

    section("references")
    write(tr("worker_recorded"))
    references = set(ledger.record_ids) | {record.record_id for record in records}
    if not references:
        write(tr("empty"))
    evidence_by_record = {record.record_id: record.evidence_ids for record in records}
    for record_id in sorted(references):
        write(record_id, latin=True, size=9)
        for evidence_id in evidence_by_record.get(record_id, []):
            write(f"  +  {evidence_id}", latin=True, size=8)
    section("verified")
    write(tr("no_verified"))
    section("created")
    write(utcnow().strftime("%Y-%m-%d %H:%M UTC"), latin=True)
    write(tr("disclaimer"))
    return bytes(pdf.output())
