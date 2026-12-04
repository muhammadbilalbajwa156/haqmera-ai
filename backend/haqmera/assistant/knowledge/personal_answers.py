"""Fill reviewed answers from records owned by the verified caller."""

from decimal import Decimal

from haqmera.api.phase3_common import job_ids
from haqmera.assistant.employment import list_employment
from haqmera.assistant.knowledge import LANGS, Answer, Entry, render_answer
from haqmera.assistant.knowledge.entries_live import (
    LAST_PAYMENT,
    LEDGER_FIELDS,
    MONTH_ATTENDANCE,
    MONTH_OUTSTANDING,
    MONTH_RECEIVED,
    NEXT_PAYDAY,
    TODAY_PAY,
    TODAY_RECEIVED,
)
from haqmera.core.interfaces import ExecutionContext, Repository
from haqmera.core.localization import Locale, date_label, money
from haqmera.ledger.engine import resolve_terms
from haqmera.ledger.receipts import reconcile_receipts
from haqmera.runtime.errors import Forbidden, Unavailable
from haqmera.schemas.common import Language, Script, pakistan_today
from haqmera.schemas.domain import WorkerProfile
from haqmera.security.consent import Consent, allows
from haqmera.storage.records import DEFAULT_EMPLOYMENT_ID
from haqmera.voice_live.briefing import last_payment, next_payday, wage_inputs, wage_terms

_CONSENT = (
    "اجرت کا ریکارڈ دیکھنے کے لیے ترتیبات میں اجازت دیں۔",
    "مزدوری دا ریکارڈ ویکھن لئی ترتیباں وچ اجازت دیو۔",
    "Allow access to wage records in Settings so I can check them.",
)
_REVIEW = (
    "کچھ ادائیگیاں دہرائی ہوئی لگتی ہیں۔ رقم کی تصدیق کے لیے ڈائری دیکھیں۔",
    "کجھ ادائیگیاں دوہریاں لگدیاں نیں۔ رقم دی تصدیق لئی ڈائری ویکھو۔",
    "Some payments may be duplicates. Check them in your Diary to verify the amount.",
)
_UNAVAILABLE = (
    "ابھی اجرت کا ریکارڈ نہیں کھل سکا۔ کچھ دیر بعد دوبارہ پوچھیں۔",
    "حالے مزدوری دا ریکارڈ نئیں کھل سکیا۔ تھوڑی دیر بعد فیر پچھو۔",
    "I couldn’t open your pay records just now. Ask again in a moment.",
)


async def read_answer(
    repo: Repository,
    ctx: ExecutionContext,
    entry: Entry,
    locale_key: str,
    *,
    profile: WorkerProfile | None,
) -> Answer:
    if entry.field is None:
        return render_answer(entry, locale_key)

    principal = ctx.principal
    if profile is not None and profile.user_id != principal.user_id:
        raise Forbidden()
    profile_data = (
        profile.model_dump(mode="json", include={"display_name", "preferred_language", "employment"})
        if profile is not None
        else None
    )
    if entry.field in LEDGER_FIELDS:
        locale = Locale(Language.URDU if locale_key == "ur-roman" else Language(locale_key), Script.NATIVE)
        column = LANGS.index(locale.language.value)
        if not allows(profile, Consent.WAGE_RECORDS):
            return Answer(entry.id, _CONSENT[column], "open_settings", False)
        ctx.charge_tool("read_personal_wage_records")
        try:
            facts, review = await _ledger_values(repo, ctx, entry.field, locale)
        except Unavailable:
            return Answer(entry.id, _UNAVAILABLE[column], None, False)
        if review:
            return Answer(entry.id, _REVIEW[column], "open_diary", False)
        return render_answer(entry, locale_key, profile_data, saved_facts=facts)

    job = None
    job_scope = None
    if profile is not None and entry.field not in {"name", "language"}:
        ctx.charge_tool("list_employment")
        try:
            jobs = await list_employment(repo, principal, include_legacy_diary=False)
            job = jobs[0].model_dump(mode="json") if jobs else None
            job_scope = jobs[0].employment_id if jobs else DEFAULT_EMPLOYMENT_ID
        except Exception:
            job = None  # the existing profile's employment details can still answer if the lookup fails
    if entry.field == "wage" and job_scope is not None and allows(profile, Consent.WAGE_RECORDS):
        ctx.charge_tool("read_personal_wage_records")
        try:
            terms = resolve_terms(await wage_terms(repo, principal, job_scope), pakistan_today())
        except Unavailable:
            terms = None
        if terms is not None:
            job = {**(job or {}), "wage_amount_pkr": terms.rate_pkr, "wage_period": terms.arrangement}
    return render_answer(entry, locale_key, profile_data, job)


async def _ledger_values(
    repo: Repository, ctx: ExecutionContext, field: str, locale: Locale
) -> tuple[dict[str, str], bool]:
    principal = ctx.principal
    today = pakistan_today()
    if field == NEXT_PAYDAY:
        job, _ = await job_ids(repo, principal, None)
        payday = next_payday(await wage_terms(repo, principal, job), today)
        return ({field: date_label(locale, payday, today)} if payday is not None else {}), False
    if field == LAST_PAYMENT:
        last, review = await last_payment(repo, principal, today)
        if last is None or review:
            return {}, review
        return {field: money(last.amount), "date": date_label(locale, last.paid_on, today)}, False

    start = today if field in {TODAY_PAY, TODAY_RECEIVED} else today.replace(day=1)
    inputs = await wage_inputs(repo, principal, start, today, today, None)
    if field in {TODAY_RECEIVED, MONTH_RECEIVED}:
        receipts, findings = reconcile_receipts(inputs.wages, inputs.records, today)
        if any(start <= finding.date <= today for finding in findings):
            return {}, True
        amounts = [receipt.amount for receipt in receipts if start <= receipt.paid_on <= today]
        return ({field: money(sum(amounts, Decimal(0)))} if amounts else {}), False

    ledger = inputs.ledger(start, today, today)
    if field == MONTH_ATTENDANCE:
        has_attendance = any(day.worked is not None for day in ledger.days)
        return ({field: str(ledger.days_worked)} if has_attendance else {}), False

    if "possible_duplicate" in ledger.missing_inputs:
        return {}, True
    if field == TODAY_PAY:
        unclear = {
            record_id
            for finding in ledger.findings
            if finding.kind == "payment_coverage"
            for record_id in finding.record_ids
        }
        amounts = [
            receipt.allocated_cash_pkr
            for receipt in ledger.receipt_allocations
            if unclear.isdisjoint(receipt.record_ids)
        ]
        return ({field: money(sum(amounts, Decimal(0)))} if amounts else {}), False

    assert field == MONTH_OUTSTANDING
    amount = ledger.outstanding_pkr
    return ({field: money(amount)} if amount is not None and ledger.record_ids else {}), False
