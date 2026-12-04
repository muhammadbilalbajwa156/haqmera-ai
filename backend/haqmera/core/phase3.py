"""Phase 3 cross-module contracts (OWNER: integrator). Implement exactly these names and signatures.

Agent A (wage intelligence) implements (pure, no I/O, Decimal only, zero model calls):
    haqmera.ledger.engine.resolve_terms(terms, day) -> EmploymentTerms | None
    haqmera.ledger.engine.compute_ledger(user_id, employment_id, start, end, *, terms, records, wage_entries,
                                         today) -> LedgerResult
    haqmera.ledger.analytics.analyse(user_id, employment_id, start, end, granularity, *, terms, records,
                                     wage_entries, today) -> WageAnalysis
    haqmera.monitoring.detectors.detect(user_id, employment_id, *, today, ledger, records, terms,
                                        wage_entries) -> list[Alert]          (pure; dedupe_key set)
    haqmera.monitoring.service.run_monitoring(store: DiaryStore, repo: Repository, user_id, *, trigger,
                                              employment_ids=None, today=None) -> MonitoringEvent
             (loads bounded windows, calls detect, upserts alerts by dedupe_key, resolves stale alerts)

Agent B (assistant & automation) implements:
    haqmera.automation.copy3.render_alert(alert, locale) -> AlertView           (templates ur/ur-roman/pa/en)
    haqmera.automation.copy3.render_notification(n, locale) -> dict[str, str]   ({"title","body"})
    haqmera.automation.reminders.next_occurrence(reminder, after_utc) -> datetime
    haqmera.automation.reminders.run_due_reminders(store, repo, now_utc, *, limit=200) -> dict[str, int]
             (idempotent: one notification per reminder occurrence via delivery_key; never calls a model)
    haqmera.automation.evidence_ai.extract_payment(llm, data: bytes, content_type, language, ctx=None)
             -> tuple[ExtractedPayment, int]    (multimodal Gemini; output re-validated; int = model calls)
    Personal Assistant diary skill + StateChangeKind.DIARY_RECORD_CREATE / REMINDER_SET proposals,
    greeting Phase 3 facts (outstanding, alerts, next payday) — zero model calls.

Agent C (infrastructure) implements:
    haqmera.storage.diary.build_diary_store(repo) -> DiaryStore   (Firestore + local-dev via Repository docs)
    API routes, PDF reports (haqmera.reports.pdf.render_report(...) -> bytes), offline sync service,
    evidence upload/download (private GCS), /internal/jobs/run-due (OIDC-verified Cloud Scheduler caller).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Protocol

from haqmera.schemas.diary import (
    Alert,
    AlertStatus,
    DiaryRecord,
    DiaryRecordPatch,
    EmploymentTerms,
    Evidence,
    MonitoringEvent,
    Notification,
    RecordKind,
    Reminder,
    ReportMeta,
)


class DiaryStore(Protocol):
    """Per-user Phase 3 persistence. Every method is scoped by the verified user_id. Implemented by Agent C."""

    # --- employment terms (versioned, append-only)
    async def list_terms(self, user_id: str, employment_id: str) -> list[EmploymentTerms]: ...
    async def add_terms(self, terms: EmploymentTerms) -> EmploymentTerms:
        """Closes the previous open version (effective_to = new.effective_from) in the same transaction."""
        ...

    # --- diary records
    async def create_record(self, record: DiaryRecord) -> tuple[DiaryRecord, bool]:
        """Idempotent on (user_id, idempotency_key) AND on record_id. Returns (stored, created).
        A different payload under an existing key/record_id raises IdempotencyConflict (never overwrites)."""
        ...

    async def create_records(self, records: list[DiaryRecord]) -> list[tuple[DiaryRecord, bool]]:
        """Atomically create records for one user, with create_record idempotency and results in input order."""
        ...

    async def get_record(self, user_id: str, record_id: str) -> DiaryRecord | None: ...
    async def list_records(
        self,
        user_id: str,
        *,
        employment_id: str | None = None,
        start: date | None = None,
        end: date | None = None,
        kinds: set[RecordKind] | None = None,
        include_deleted: bool = False,
        limit: int = 500,
    ) -> list[DiaryRecord]:
        """Bounded by date window (work_date, or payment_date for undated payments). Ordered by date, then created."""
        ...

    async def update_record(self, user_id: str, record_id: str, patch: DiaryRecordPatch) -> DiaryRecord:
        """Transactional. patch.base_version must equal the stored version (else Conflict). Appends a revision
        with the previous values to history and increments version."""
        ...

    async def delete_record(self, user_id: str, record_id: str, base_version: int, reason: str | None) -> DiaryRecord:
        """Soft delete (status=deleted) with history; excluded from calculations."""
        ...

    # --- alerts
    async def upsert_alert(self, alert: Alert) -> tuple[Alert, bool]:
        """Keyed by (user_id, dedupe_key). Returns (stored, created). Keeps a READ/DISMISSED status unless the
        alert's amount or period changed (then it becomes ACTIVE again)."""
        ...

    async def list_alerts(
        self, user_id: str, *, statuses: set[AlertStatus] | None = None, limit: int = 50
    ) -> list[Alert]: ...
    async def get_alert(self, user_id: str, alert_id: str) -> Alert | None: ...
    async def set_alert_status(self, user_id: str, alert_id: str, status: AlertStatus) -> Alert: ...
    async def resolve_alert_if_unchanged(self, user_id: str, alert_id: str, expected_updated_at: datetime) -> bool:
        """Resolve an open alert only if its updated_at still matches the monitoring snapshot."""
        ...

    async def record_monitoring(self, event: MonitoringEvent) -> None: ...

    # --- reminders & notifications
    async def list_reminders(self, user_id: str) -> list[Reminder]: ...
    async def put_reminder(self, reminder: Reminder) -> Reminder: ...
    async def create_reminder_if_absent(self, reminder: Reminder) -> bool:
        """Create by reminder ID without modifying a stored reminder."""
        ...

    async def get_reminder(self, user_id: str, reminder_id: str) -> Reminder | None: ...
    async def list_due_reminders(self, now_utc: datetime, *, limit: int = 200) -> list[Reminder]:
        """CROSS-USER (scheduler only): enabled reminders with next_run_at <= now. Never exposed to workers."""
        ...

    async def claim_reminder_run(self, reminder: Reminder, delivery_key: str, next_run_at: datetime) -> bool:
        """Transactional compare-and-set on last_delivery_key; False if this occurrence was already delivered."""
        ...

    async def claim_and_notify(
        self, reminder: Reminder, delivery_key: str, next_run_at: datetime, notification: Notification
    ) -> bool:
        """Compare against the reminder snapshot and advance with a delivery-keyed notification atomically.

        True means a notification was created. An already delivered occurrence can advance without a second notice.
        """
        ...

    async def add_notification(self, notification: Notification) -> bool:
        """Idempotent on (user_id, delivery_key)."""
        ...

    async def list_notifications(
        self, user_id: str, *, unread_only: bool = False, limit: int = 50
    ) -> list[Notification]: ...

    # --- evidence & reports metadata (bytes live in private object storage)
    async def put_evidence(self, evidence: Evidence) -> None: ...
    async def get_evidence(self, user_id: str, evidence_id: str) -> Evidence | None: ...
    async def put_report(self, meta: ReportMeta) -> None: ...
    async def get_report(self, user_id: str, report_id: str) -> ReportMeta | None: ...


class ObjectStore(Protocol):
    """Private blob storage (GCS in production, local directory in development). Implemented by Agent C."""

    async def put(self, path: str, data: bytes, content_type: str) -> None: ...
    async def get(self, path: str) -> bytes | None: ...
    async def delete(self, path: str) -> None: ...
    async def delete_prefix(self, prefix: str) -> int: ...
