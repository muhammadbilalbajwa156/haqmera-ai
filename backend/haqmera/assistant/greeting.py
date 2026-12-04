"""Proactive returning-user briefing — deterministic, zero model calls.

Every number comes from confirmed database records (wage entries, pending confirmations) and is returned with
the IDs of the records it was computed from. Missing data is said to be missing, never estimated.
The frontend triggers this on app open / return to foreground; no live AI session is kept open.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
from zoneinfo import ZoneInfo

from haqmera.assistant import copy, store
from haqmera.assistant.employment import list_employment
from haqmera.assistant.localisation import localisation
from haqmera.assistant.preferences import get_preferences
from haqmera.automation import copy3
from haqmera.automation.integrations import diary_store
from haqmera.automation.reminders import ensure_default_reminders, payday_on_or_after
from haqmera.core.interfaces import Principal, Repository
from haqmera.core.localization import Locale, for_speech, money
from haqmera.ledger.engine import proration_context_start
from haqmera.ledger.receipts import reconcile_receipts
from haqmera.schemas.assistant import (
    PAKISTAN_TZ,
    AssistantAction,
    GreetingEvent,
    GreetingFact,
    GreetingFrequency,
    GreetingRequest,
    GreetingResponse,
    ListeningPolicy,
)
from haqmera.schemas.common import utcnow
from haqmera.schemas.diary import (
    AlertKind,
    AlertSeverity,
    AlertStatus,
    CalculationStatus,
    DiaryRecord,
    RecordStatus,
)
from haqmera.schemas.domain import WageEntry
from haqmera.security.consent import Consent, allows
from haqmera.storage.diary import DiaryRepository, _Transaction
from haqmera.tools.wage_calculator import compare_wage_days

DUPLICATE_WINDOW = timedelta(minutes=10)
_LEGACY_BRIEFING_LIMIT = 62
_DIARY_BRIEFING_LIMIT = 500


_REVIEW_RECEIPTS = (
    "ڈائری میں ایک جیسی ادائیگیوں کو دیکھ لیں تاکہ رقم کا حساب ہو سکے۔",
    "Diary mein aik jaisi adaigiyan dekh lein taake raqam ka hisaab ho sakay.",
    "ڈائری وچ اکّو جہیاں ادائیگیاں ویکھ لو تاں جو رقم دا حساب ہو سکے۔",
    "Review the matching payments in your diary to confirm the total.",
)
_MORE_RECORDS = (
    "ادائیگیوں کی پوری رقم دیکھنے کے لیے ڈائری کھولیں۔",
    "Adaigiyon ki poori raqam dekhne ke liye diary kholein.",
    "ادائیگیاں دی پوری رقم ویکھن لئی ڈائری کھولو۔",
    "Open your diary to see all your payments.",
)


def local_today() -> date:
    return utcnow().astimezone(ZoneInfo(PAKISTAN_TZ)).date()


class GreetingService:
    def __init__(self, repo: Repository) -> None:
        self.repo = repo

    async def greet(
        self, principal: Principal, req: GreetingRequest, *, reserve_playback: bool = True
    ) -> GreetingResponse:
        user_id = principal.user_id
        prefs = await get_preferences(self.repo, user_id)
        locale = Locale(prefs.language, prefs.script)
        # Records are dated in Pakistan time; the device clock may be wrong or in another zone, so it is ignored.
        today = local_today()
        profile = await self.repo.get_profile(user_id)
        pick = lambda table, key, **v: copy.pick(table, key, locale, prefs.assistant_voice).format(**v)  # noqa: E731
        action = lambda key: AssistantAction(action=key, label=copy.pick(copy.ACTION_LABELS, key, locale))  # noqa: E731

        # First opening / not onboarded: the Urdu welcome and language question (spoken unless quiet).
        if profile is None or not profile.onboarding_completed:
            welcome_locale = locale if prefs.language_confirmed else Locale()
            text = copy.pick(copy.QUESTIONS, "language" if not prefs.language_confirmed else "name", welcome_locale)
            if prefs.language_confirmed:
                text = (
                    copy.pick(copy.GREETING, "hello", welcome_locale)
                    + " "
                    + copy.pick(copy.ACTION_LABELS, "open_onboarding", welcome_locale)
                )
            return self._response(
                req,
                prefs,
                welcome_locale,
                [text],
                [],
                [action("open_onboarding")],
                "onboarding_required",
                speak=not prefs.quiet_mode,
            )

        # Frequency, consent and duplicate controls (manual replay bypasses frequency/duplicate, not quiet mode).
        segments, facts, actions = await self._briefing(
            principal,
            profile.display_name,
            today,
            pick,
            action,
            locale,
            phase3_allowed=allows(profile, Consent.WAGE_RECORDS),
        )
        content_hash = sha256("|".join(segments).encode()).hexdigest()[:16]

        async def reserve(tx: _Transaction) -> str:
            key = today.isoformat()
            history = await tx.read("greetings", key) or {}
            now = utcnow()
            spoken = history.get("spoken", False)
            last_at = history.get("last_spoken_at", history.get("last_at") if spoken else None)
            last_hash = history.get("last_spoken_hash", history.get("last_hash") if spoken else None)
            reason = "ok"
            if req.event != GreetingEvent.MANUAL_REPLAY:
                if not prefs.auto_greeting or prefs.greeting_frequency == GreetingFrequency.OFF:
                    reason = "disabled"
                elif prefs.greeting_frequency == GreetingFrequency.ONCE_PER_DAY and spoken:
                    reason = "frequency"
                elif last_hash == content_hash and last_at and now - _parse_time(last_at) < DUPLICATE_WINDOW:
                    reason = "duplicate"
            if reason == "ok" and prefs.quiet_mode:
                reason = "quiet_mode"
            tx.write(
                "greetings",
                key,
                {
                    "local_date": key,
                    "count": int(history.get("count", 0)) + 1,
                    "last_at": now.isoformat(),
                    "last_hash": content_hash,
                    "last_event": req.event.value,
                    "last_spoken_at": now.isoformat() if reason == "ok" else last_at,
                    "last_spoken_hash": content_hash if reason == "ok" else last_hash,
                    "spoken": spoken or reason == "ok",
                    "schema_version": 2,
                },
            )
            return reason

        if reserve_playback:
            reason = await DiaryRepository(getattr(self.repo, "diary_backend", self.repo))._atomic(user_id, reserve)
        else:
            reason = "quiet_mode" if prefs.quiet_mode else "ok"
        return self._response(req, prefs, locale, segments, facts, actions, reason, speak=reason == "ok")

    async def _briefing(self, principal, name, today, pick, action, locale, *, phase3_allowed):  # type: ignore[no-untyped-def]
        user_id = principal.user_id
        month_start = today.replace(day=1)
        history_start = proration_context_start(month_start) if phase3_allowed else month_start
        entries = await self.repo.list_wage_entries(
            user_id, start=history_start, end=today, limit=_LEGACY_BRIEFING_LIMIT + 1
        )
        incomplete = len(entries) > _LEGACY_BRIEFING_LIMIT
        phase3_segments: list[str] = []
        phase3_facts: list[GreetingFact] = []
        phase3_actions: list[AssistantAction] = []
        diary: list[DiaryRecord] = []
        has_terms = False
        if phase3_allowed:
            scoped = await self._diary_facts(
                principal, today, history_start, locale, entries, phase3_segments, phase3_facts, phase3_actions
            )
            if scoped is not None:
                entries, diary, has_terms, diary_incomplete = scoped
                incomplete = incomplete or diary_incomplete
        receipts, collisions = reconcile_receipts(entries, diary, today)
        receipts = [receipt for receipt in receipts if month_start <= receipt.paid_on <= today]
        collisions = [finding for finding in collisions if month_start <= finding.date <= today]
        today_receipts = [receipt for receipt in receipts if receipt.paid_on == today]
        diary_receipts = any(receipt.diary is not None for receipt in receipts)
        segments = [pick(copy.GREETING, "hello_name", name=name) if name else pick(copy.GREETING, "hello")]
        facts: list[GreetingFact] = []
        actions: list[AssistantAction] = []
        if incomplete:
            segments.append(copy3.pick(_MORE_RECORDS, locale))
            actions.append(action("wage_check"))
        elif today_receipts and not any(finding.date == today for finding in collisions):
            total = sum((receipt.amount for receipt in today_receipts), Decimal(0))
            if diary_receipts:
                segments.append(pick(copy3.GREETING, "today_received", amount=money(total)))
            else:
                segments.append(pick(copy.GREETING, "today_recorded", amount=money(total)))
            ids = sorted({identifier for receipt in today_receipts for identifier in receipt.record_ids})
            facts.append(GreetingFact(key="today_total", value=str(total), source_record_ids=ids))
        elif not today_receipts:
            segments.append(pick(copy.GREETING, "today_missing"))
            actions.append(action("record_wage"))
        if incomplete:
            pass  # A bounded read cannot establish the full-period totals.
        elif collisions:
            segments.append(copy3.pick(_REVIEW_RECEIPTS, locale))
            actions.append(AssistantAction(action="review_alerts", label=copy3.pick(copy3.REVIEW_LABEL, locale)))
        elif receipts:
            month_total = sum((receipt.amount for receipt in receipts), Decimal(0))
            if diary_receipts:
                segments.append(pick(copy3.GREETING, "month_received", amount=money(month_total)))
            else:
                segments.append(pick(copy.GREETING, "month_total", amount=money(month_total)))
            ids = sorted({identifier for receipt in receipts for identifier in receipt.record_ids})
            facts.append(GreetingFact(key="month_total", value=str(month_total), source_record_ids=ids))
            facts.append(GreetingFact(key="records_this_month", value=str(len(receipts)), source_record_ids=ids))
        else:
            segments.append(pick(copy.GREETING, "month_none"))
        if entries and not (incomplete or has_terms or diary_receipts or collisions):
            profile = await self.repo.get_profile(user_id)
            monthly = [entry for entry in entries if entry.work_date >= month_start]
            short = [item for item in compare_wage_days(monthly, profile.employment) if item.comparison.underpaid]
            if short:
                shortfall = -sum((item.comparison.difference_pkr for item in short), Decimal(0))
                ids = sorted({identifier for item in short for identifier in item.source_record_ids})
                segments.append(pick(copy.GREETING, "shortfall", amount=money(shortfall)))
                facts.append(GreetingFact(key="month_shortfall", value=str(shortfall), source_record_ids=ids))
                actions.append(action("wage_check"))
        pending = await self.repo.list_pending_confirmations(user_id)
        if pending:
            segments.append(pick(copy.GREETING, "pending", count=len(pending)))
            facts.append(
                GreetingFact(
                    key="pending_confirmations",
                    value=str(len(pending)),
                    source_record_ids=[p.confirmation_id for p in pending],
                )
            )
            actions.append(action("review_pending"))
        segments.extend(phase3_segments)
        facts.extend(phase3_facts)
        segments.append(pick(copy.GREETING, "invite"))
        return segments, facts, (phase3_actions + actions)[:3]

    async def _diary_facts(
        self,
        principal: Principal,
        today: date,
        history_start: date,
        locale: Locale,
        wage_entries: list[WageEntry],
        segments: list[str],
        facts: list[GreetingFact],
        actions: list[AssistantAction],
    ) -> tuple[list[WageEntry], list[DiaryRecord], bool, bool] | None:
        store3 = diary_store(self.repo)
        if store3 is None:
            return None
        uid = principal.user_id
        await ensure_default_reminders(store3, uid, utcnow())
        jobs = [job for job in await list_employment(self.repo, principal) if job.user_id == uid]
        primary = next((job for job in jobs if job.is_primary), None)
        alerts = await store3.list_alerts(uid, statuses={AlertStatus.ACTIVE})
        priority = {AlertSeverity.IMPORTANT: 2, AlertSeverity.WARNING: 1, AlertSeverity.INFO: 0}
        important = max(
            (alert for alert in alerts if alert.user_id == uid and alert.status == AlertStatus.ACTIVE),
            key=lambda alert: (
                alert.kind == AlertKind.CONSECUTIVE_UNDERPAYMENT,
                priority[alert.severity],
                alert.updated_at,
                alert.alert_id,
            ),
            default=None,
        )
        if important is not None:
            segments.append(copy3.pick(copy3.ALERT_COPY[important.kind][1], locale))
            facts.append(
                GreetingFact(
                    key="active_alert",
                    value=important.kind.value,
                    source_record_ids=important.record_ids or [important.alert_id],
                )
            )
            actions.append(AssistantAction(action="review_alerts", label=copy3.pick(copy3.REVIEW_LABEL, locale)))

        job = next(
            (job for job in jobs if important is not None and job.employment_id == important.employment_id),
            primary or (jobs[0] if len(jobs) == 1 else None),
        )
        if job is not None or not jobs:
            start = today.replace(day=1)
            job_id = job.employment_id if job is not None else "primary-job"
            primary_id = primary.employment_id if primary is not None else "primary-job"
            entries = [
                entry.model_copy(update={"employment_id": job_id})
                for entry in wage_entries
                if entry.user_id == uid and (entry.employment_id or primary_id) == job_id
            ]
            dated = await store3.list_records(
                uid, employment_id=job_id, start=history_start, end=today, limit=_DIARY_BRIEFING_LIMIT + 1
            )
            fetch_allocatable = getattr(store3, "list_allocatable_records", None)
            allocatable = (
                await fetch_allocatable(uid, job_id, start, today, limit=_DIARY_BRIEFING_LIMIT + 1)
                if fetch_allocatable
                else []
            )
            page_full = max(len(dated), len(allocatable)) > _DIARY_BRIEFING_LIMIT
            records = {
                row.record_id: row
                for row in dated + allocatable
                if row.user_id == uid and row.employment_id == job_id and row.status == RecordStatus.ACTIVE
            }
            terms = [
                term
                for term in await store3.list_terms(uid, job_id)
                if term.user_id == uid and term.employment_id == job_id
            ]
            payday_with_source = [
                (payday, term.terms_id) for term in terms if (payday := payday_on_or_after(term, today)) is not None
            ]
            self._outstanding_fact(
                uid,
                job_id,
                today,
                locale,
                terms,
                entries,
                list(records.values()),
                segments,
                facts,
                label=(job.employer_name or job.occupation or job_id) if job is not None and len(jobs) > 1 else None,
                page_full=len(wage_entries) > _LEGACY_BRIEFING_LIMIT or page_full,
            )
            if important is not None:
                segments.append(copy3.pick(copy3.HELP, locale))
            if payday_with_source:
                payday, terms_id = min(payday_with_source)
                segments.append(copy3.pick(copy3.GREETING["next_payday"], locale).format(date=f"{payday:%d-%m-%Y}"))
                facts.append(GreetingFact(key="next_payday", value=payday.isoformat(), source_record_ids=[terms_id]))
            return entries, list(records.values()), bool(terms), page_full
        if important is not None:
            segments.append(copy3.pick(copy3.HELP, locale))
        return None

    def _outstanding_fact(
        self, user_id, job_id, today, locale, terms, entries, records, segments, facts, *, label, page_full
    ):  # type: ignore[no-untyped-def]
        try:
            from haqmera.ledger.engine import compute_ledger
        except ModuleNotFoundError as exc:
            if exc.name not in {"haqmera.ledger", "haqmera.ledger.engine"}:
                raise
            return
        start = today.replace(day=1)
        # A full page cannot establish completeness for the period.
        if not (entries or records) or page_full:
            return
        ledger = compute_ledger(
            user_id,
            job_id,
            start,
            today,
            terms=terms,
            records=records,
            wage_entries=entries,
            today=today,
        )
        if ledger.status != CalculationStatus.COMPLETE or ledger.outstanding_pkr is None:
            return
        line = copy3.pick(copy3.GREETING["outstanding"], locale).format(amount=money(ledger.outstanding_pkr))
        segments.append(f"{label}. {line}" if label else line)
        facts.append(
            GreetingFact(
                key="month_outstanding", value=str(ledger.outstanding_pkr), source_record_ids=ledger.record_ids
            )
        )

    def _response(self, req, prefs, locale, segments, facts, actions, reason, *, speak):  # type: ignore[no-untyped-def]
        text = " ".join(segments)
        listen = prefs.voice_first and speak
        greeting_id = sha256(f"{req.event}|{text}|{utcnow().isoformat()}".encode()).hexdigest()[:20]
        return GreetingResponse(
            greeting_id=greeting_id,
            speak=speak,
            reason=reason,
            text=text,
            speak_segments=[for_speech(s) for s in segments] if speak else [],
            facts=facts,
            recommendations=actions,
            listen=ListeningPolicy(enabled=listen, timeout_seconds=prefs.listening_timeout_seconds),
            requires_user_gesture=req.client_platform == "web",
            fallback_prompt=copy.pick(copy.GREETING, "tap_to_hear", locale),
            localisation=localisation(locale.language, locale.script),
            model_calls=0,
        )


def _parse_time(value: str):  # type: ignore[no-untyped-def]
    from datetime import datetime

    return datetime.fromisoformat(value)


async def record_greeting_shown(repo: Repository, user_id: str) -> None:
    await store.record_activity(repo, user_id, "greeting_shown")
