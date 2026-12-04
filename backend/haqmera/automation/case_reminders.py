"""One-time case and complaint reminders backed by the Phase 3 scheduler."""

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from haqmera.core.interfaces import Repository
from haqmera.schemas.assistant import Preferences
from haqmera.schemas.diary import Notification, Reminder, ReminderKind
from haqmera.schemas.domain import WorkerProfile
from haqmera.schemas.rights import CaseInternalStatus, ComplaintStatus
from haqmera.security.consent import Consent, allows
from haqmera.storage.diary import DiaryRepository, _Transaction
from haqmera.storage.records import document_id, key_digest

KARACHI = ZoneInfo("Asia/Karachi")
REMINDER_TIME = time(20)
DRAFT_IDLE_DAYS = 3
ACTIVE_STATUSES = {CaseInternalStatus.OPEN, CaseInternalStatus.AWAITING_USER, CaseInternalStatus.WAITING_AUTHORITY}
CASE_REMINDER_COPY = {
    ReminderKind.COMPLAINT_INCOMPLETE: (
        ("نامکمل شکایت", "Namukammal shikayat", "ادھوری شکایت", "Unfinished complaint"),
        (
            "جب آپ تیار ہوں تو اپنی شکایت کا مسودہ دیکھ لیں۔",
            "Jab aap tayyar hon to apni shikayat ka maswada dekh lein.",
            "جدوں تسی تیار ہوو، اپنی شکایت دا مسودہ ویکھ لو۔",
            "Review your complaint draft when you are ready.",
        ),
    ),
    ReminderKind.APPROVAL_PENDING: (
        ("مسودہ جائزے کے لیے", "Maswada jaizay ke liye", "مسودے دا جائزہ", "Draft ready for review"),
        (
            "اپنی شکایت کا مسودہ دیکھیں اور فیصلہ کریں کہ اسے منظور کرنا ہے یا بدلنا ہے۔",
            "Apni shikayat ka maswada dekhein aur faisla karein ke ise manzoor karna hai ya badalna hai.",
            "اپنی شکایت دا مسودہ ویکھو تے فیصلہ کرو کہ منظور کرنا اے یا بدلنا اے۔",
            "Review your complaint draft and decide whether to approve it or make changes.",
        ),
    ),
    ReminderKind.EVIDENCE_MISSING: (
        ("مزید ثبوت", "Mazeed saboot", "ہور ثبوت", "Additional evidence"),
        (
            "جائزے میں درج ثبوت کی فہرست دیکھیں اور جو دستیاب ہو وہ شامل کریں۔",
            "Jaizay mein darj saboot ki fehrist dekhein aur jo dastiyab ho woh shamil karein.",
            "جائزے وچ ثبوت دی فہرست ویکھو تے جیہڑا ملے اوہ شامل کرو۔",
            "Check the evidence listed in your investigation and add anything you have.",
        ),
    ),
    ReminderKind.CASE_FOLLOW_UP: (
        ("کیس کی یاد دہانی", "Case ki yaad dehani", "کیس دی یاد دہانی", "Case follow-up"),
        (
            "آج اپنے کیس کی تفصیل اور اگلے اقدامات دیکھ لیں۔",
            "Aaj apne case ki tafseel aur aglay iqdamat dekh lein.",
            "اج اپنے کیس دی تفصیل تے اگلا قدم ویکھ لو۔",
            "Check your case details and next steps today.",
        ),
    ),
    ReminderKind.DOCUMENTS_REQUESTED: (
        ("مانگی گئی دستاویزات", "Maangi gayi dastavezaat", "منگے گئے کاغذ", "Requested documents"),
        (
            "اپنے کیس میں درج دستاویزات کی درخواست دیکھ لیں۔",
            "Apne case mein darj dastavezaat ki darkhwast dekh lein.",
            "اپنے کیس وچ کاغذاں دی منگ ویکھ لو۔",
            "Review the request for documents you recorded in your case.",
        ),
    ),
}

_TARGETS = {
    ReminderKind.COMPLAINT_INCOMPLETE: "complaints",
    ReminderKind.APPROVAL_PENDING: "complaints",
    ReminderKind.EVIDENCE_MISSING: "investigations",
    ReminderKind.CASE_FOLLOW_UP: "cases",
    ReminderKind.DOCUMENTS_REQUESTED: "cases",
}


def register_case_reminder_copy() -> None:
    from haqmera.automation.copy3 import REMINDER_COPY

    REMINDER_COPY.update(CASE_REMINDER_COPY)


async def stage_case_reminder(
    tx: _Transaction,
    uid: str,
    kind: ReminderKind,
    target: str,
    when: datetime,
    *,
    revision: str = "",
    employment_id: str | None = None,
) -> None:
    if kind == ReminderKind.COMPLAINT_INCOMPLETE:
        earliest = when.astimezone(KARACHI) + timedelta(days=DRAFT_IDLE_DAYS)
        due = datetime.combine(earliest.date(), REMINDER_TIME, KARACHI)
        when = (due if due >= earliest else due + timedelta(days=1)).astimezone(UTC)
    reminder_id = key_digest(f"{kind.value}:{target}:{revision}")
    if await tx.read("reminders", reminder_id) is not None:
        return
    tx.write(
        "reminders",
        reminder_id,
        Reminder(
            reminder_id=reminder_id,
            user_id=uid,
            kind=kind,
            employment_id=employment_id,
            local_time=REMINDER_TIME,
            next_run_at=when,
        ),
    )
    tx.write("sync", f"case-reminder-{reminder_id}", {"target": target, "revision": revision})


async def _current_target(tx: _Transaction, reminder: Reminder) -> str | None:
    binding = await tx.read("sync", f"case-reminder-{reminder.reminder_id}")
    if binding is None:
        return None
    kind = reminder.kind
    target = binding["target"]
    row = await tx.read(_TARGETS[kind], document_id(target))
    if row is None or row.get("user_id") != reminder.user_id or row.get("deleted_at"):
        return None
    revision = binding["revision"]
    if kind in {ReminderKind.COMPLAINT_INCOMPLETE, ReminderKind.APPROVAL_PENDING}:
        statuses = {ComplaintStatus.AWAITING_REVIEW}
        if kind == ReminderKind.COMPLAINT_INCOMPLETE:
            statuses.add(ComplaintStatus.DRAFT)
        return target if row["status"] in statuses and str(row["version_lock"]) == revision else None
    if kind == ReminderKind.EVIDENCE_MISSING:
        return target if row["missing_evidence"] else None
    if row["internal_status"] not in ACTIVE_STATUSES:
        return None
    if kind == ReminderKind.CASE_FOLLOW_UP and row.get("next_follow_up") != revision:
        return None
    return target


class _CaseDelivery(DiaryRepository):
    """Add a source and preference guard to the existing delivery transaction."""

    def __init__(self, repo: Repository, reminder: Reminder, now: datetime, next_run: datetime) -> None:
        super().__init__(repo)
        self.reminder = reminder
        self.now = now
        self.next_run = next_run
        self.outcome = "skipped"

    async def _atomic(self, uid, operation):
        reminder = self.reminder

        async def guarded(tx: _Transaction):
            self.outcome = "skipped"
            row = await tx.read("reminders", reminder.reminder_id)
            if row is None or Reminder.model_validate(row) != reminder or not reminder.enabled:
                return False
            target = await _current_target(tx, reminder)
            if target is None:
                retired = reminder.model_copy(update={"enabled": False, "updated_at": self.now})
                tx.write("reminders", reminder.reminder_id, retired)
                self.outcome = "retired"
                return False
            raw_profile = await tx.read("profile", "current")
            profile = WorkerProfile.model_validate(raw_profile) if raw_profile else None
            raw_prefs = await tx.read("preferences", "current")
            prefs = Preferences.model_validate(raw_prefs) if raw_prefs else Preferences()
            if prefs.quiet_mode or not allows(profile, Consent.WAGE_RECORDS):
                deferred = reminder.model_copy(update={"next_run_at": self.next_run, "updated_at": self.now})
                tx.write("reminders", reminder.reminder_id, deferred)
                self.outcome = "deferred"
                return False
            notified = await operation(tx)
            advanced = Reminder.model_validate(await tx.read("reminders", reminder.reminder_id))
            tx.write("reminders", reminder.reminder_id, advanced.model_copy(update={"enabled": False}))
            self.outcome = "notified" if notified else "retired"
            return notified

        return await super()._atomic(uid, guarded)


async def dispatch_case_reminder(repo: Repository, reminder: Reminder, now: datetime, next_run: datetime) -> str:
    uid = reminder.user_id
    key = f"{reminder.reminder_id}:once"
    delivery = _CaseDelivery(repo, reminder, now, next_run)
    await delivery.claim_and_notify(
        reminder,
        key,
        next_run,
        Notification(
            notification_id=key_digest(f"{uid}:{key}"),
            user_id=uid,
            source="reminder",
            source_id=reminder.reminder_id,
            delivery_key=key,
            message_key=reminder.kind.value,
            created_at=now,
        ),
    )
    return delivery.outcome
