"""Conservative, exact approval phrases and financial readback checks."""

import re

from haqmera.core.interfaces import ExecutionContext, Repository
from haqmera.core.localization import Locale
from haqmera.schemas.assistant import EmploymentProfile
from haqmera.schemas.envelope import PendingConfirmation, StateChangeKind
from haqmera.storage.records import primary_employment_id
from haqmera.tools.number_parser import grounded_span, normalize_text
from haqmera.voice.sessions import digest

MIN_CONFIRM_CONFIDENCE = 0.8
_YES = {
    "yes",
    "haan",
    "han",
    "haan ji",
    "han ji",
    "ji haan",
    "ji han",
    "ہاں",
    "ہاں جی",
    "جی ہاں",
    "ہاں جی ہاں",
    "ہاں جِی",
}
_NO = {"no", "nahi", "nahin", "nai", "nahi ji", "نہیں", "نئیں", "نئی", "جی نہیں", "نہیں جی", "نئیں جی"}
_UNCERTAIN_NUMBER = re.compile(
    r"\b(?:pandrah|pandra|pandran|pachas|pachaas|پندرہ|پندرہں|پندراں|پچاس)\s+(?:sau|so|سو)\b"
    r"|\b(?:ساڑھے|ساڈھے|ساڈے|sarhe|saadhe|saadhey|saarhay)\s+(?:بارہ|باراں|barah|baran|baara)\s+(?:sau|so|سو)\b"
    r"|\b(?:dedh|derh|ڈیڑھ)\s+(?:hazar|hazaar|ہزار)\b|\b\d+(?:\.\d+)?\s*k\b"
)
_UNCERTAIN_DATE = re.compile(r"\b(?:kal|parson|parso|کل|پرسوں)\b")
_EMPLOYER = re.compile(
    r"\b(?:employer|boss|company|thekedar|thekaydar|malik|ٹھیکیدار|مالک|کمپنی|آجر)\b"
    r"|\b(?:paid (?:by|from)|payment from|got paid (?:at|by|from)|received .*? from)\b"
)
_ASK = {
    "en": "Please say yes or no clearly, or use the approval buttons.",
    "ur": "براہِ کرم صاف ہاں یا نہیں کہیں، یا بٹن استعمال کریں۔",
    "ur-roman": "Saaf haan ya nahi kahain, ya button istemal karein.",
    "pa": "مہربانی کر کے صاف ہاں یا نئیں آکھو، یا بٹن ورتو۔",
}
_CLOSED = {
    "en": "This review has closed. Open the session to check your latest action.",
    "ur": "یہ جائزہ بند ہو چکا ہے۔ تازہ کارروائی دیکھنے کے لیے سیشن کھولیں۔",
    "ur-roman": "Yeh review band ho gaya hai. Taza karwai dekhnay ke liye session kholain.",
    "pa": "ایہہ جائزہ بند ہو گیا اے۔ تازہ کارروائی ویکھن لئی سیشن کھولو۔",
}
_JOB = {
    "en": "To choose a specific employer, select the job and review a new entry.",
    "ur": "کسی خاص آجر کے لیے کام منتخب کریں اور نیا اندراج دیکھیں۔",
    "ur-roman": "Khaas employer ke liye kaam chunain aur nayi entry dekhain.",
    "pa": "خاص مالک لئی کم چنو تے نواں اندراج ویکھو۔",
}
_PRIMARY = {
    "en": "The primary job is {job}.",
    "ur": "بنیادی کام {job}۔",
    "ur-roman": "Bunyadi kaam {job}.",
    "pa": "بنیادی کم {job}۔",
}
_UNNAMED = {
    "en": "This entry has no named employer.",
    "ur": "اس اندراج میں آجر کا نام درج نہیں ہے۔",
    "ur-roman": "Is entry mein employer ka naam darj nahi hai.",
    "pa": "ایس اندراج وچ مالک دا ناں درج نئیں۔",
}


def decision(text: str, confidence: float | None) -> bool | None:
    if confidence is not None and confidence < MIN_CONFIRM_CONFIDENCE:
        return None
    # Questions, commas and extra words are meaningful ambiguity. Trim sentence-ending punctuation only.
    phrase = re.sub(r"[.۔!]$", "", normalize_text(text)).strip()
    return True if phrase in _YES else False if phrase in _NO else None


def confirmation_prompt(locale: Locale) -> str:
    return _ASK[locale.key]


def closed_review(locale: Locale) -> str:
    return _CLOSED[locale.key]


def wage_review(
    pending: PendingConfirmation,
    transcript: str,
    confidence: float | None,
    *,
    primary_name: str | None = None,
    other_job_heard: bool = False,
) -> tuple[str, list[str], bool]:
    proposed = pending.change.summary_for_user
    if pending.change.kind not in {StateChangeKind.WAGE_RECORD_CREATE, StateChangeKind.DIARY_RECORD_CREATE}:
        return proposed, [], False
    normalized = normalize_text(transcript)
    flags = []
    if confidence is None or confidence < MIN_CONFIRM_CONFIDENCE:
        flags.append("verify_transcription")
    if _UNCERTAIN_NUMBER.search(normalized):
        flags.append("verify_amount")
    if _UNCERTAIN_DATE.search(normalized):
        flags.append("verify_date")
    requires_job = False
    if pending.change.kind == StateChangeKind.WAGE_RECORD_CREATE:
        locale = Locale(pending.reply_language, pending.reply_script)
        requires_job = other_job_heard or grounded_span(primary_name, transcript) or bool(_EMPLOYER.search(normalized))
        job = _PRIMARY[locale.key].format(job=primary_name) if primary_name else _UNNAMED[locale.key]
        split = re.search(r"(?<=[.۔])\s+(?=\S)", proposed)
        if split:
            suffix = _JOB[locale.key] if requires_job else proposed[split.end() :]
            proposed = f"{proposed[: split.start()]} {job} {suffix}"
        else:
            proposed = f"{proposed} {job}"
            if requires_job:
                proposed = f"{proposed} {_JOB[locale.key]}"
    if requires_job:
        flags.append("select_employer")
    return proposed, flags, requires_job


async def primary_job_for_review(
    repo: Repository,
    uid: str,
    ctx: ExecutionContext,
    transcript: str = "",
) -> tuple[str, str | None, bool]:
    ctx.charge_tool("list_employment")
    docs = await repo.list_docs(uid, "employment", limit=20)
    identifier = primary_employment_id(docs, uid)
    jobs = [EmploymentProfile.model_validate(doc) for doc in docs if doc.get("user_id") == uid]
    primary = next((job for job in jobs if job.employment_id == identifier), None)
    name = (primary.employer_name or primary.occupation) if primary else None
    # Keep a digest of the reviewed selection in the session. The employment record owns its name.
    binding = digest(uid, identifier, name, primary.version if primary else None)
    other_job = any(
        job.employment_id != identifier
        and (grounded_span(job.employer_name, transcript) or grounded_span(job.occupation, transcript))
        for job in jobs
    )
    return binding, name, other_job


def financial_readback(pending: PendingConfirmation) -> list[dict[str, str]]:
    """Take amount and date only from the persisted proposal, never from model output."""
    payload = pending.change.payload
    if pending.change.kind == StateChangeKind.WAGE_RECORD_CREATE:
        rows = [{"amount_pkr": payload.get("amount_received_pkr"), "work_date": payload.get("work_date")}]
    elif pending.change.kind == StateChangeKind.DIARY_RECORD_CREATE:
        rows = payload.get("records", [])
    else:
        return []
    return [
        {key: str(record[key]) for key in ("amount_pkr", "work_date", "payment_date") if record.get(key) is not None}
        for record in rows
        if isinstance(record, dict) and record.get("amount_pkr") is not None
    ]
