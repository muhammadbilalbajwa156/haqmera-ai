"""Deterministic period calculations, discrepancies, and versioned employment terms."""

import asyncio
from dataclasses import dataclass
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, Request
from pydantic import Field

from haqmera.api.alerts import render_alert_view
from haqmera.api.errors import API_ERROR_RESPONSES
from haqmera.api.phase3_common import (
    DEFAULT_EMPLOYMENT_ID,
    JobQuery,
    Phase3Id,
    check_period,
    diary_store,
    integration,
    job_ids,
    monitor,
    worker_locale,
)
from haqmera.api.routes import Caller, IdempotencyKey, ok
from haqmera.ledger.engine import pay_cycle_window
from haqmera.ledger.receipts import load_receipt_context
from haqmera.runtime.errors import InvalidRequest
from haqmera.runtime.idempotency import validate_key
from haqmera.schemas.assistant import Weekday
from haqmera.schemas.common import ApiResponse, StrictModel
from haqmera.schemas.diary import (
    Alert,
    AlertKind,
    AlertStatus,
    AlertView,
    DiaryRecord,
    EmploymentTerms,
    Granularity,
    LedgerResult,
    TermsCreate,
    WageAnalysis,
)
from haqmera.schemas.domain import WageEntry
from haqmera.security.consent import Consent, require_consent
from haqmera.storage.records import key_digest

router = APIRouter(
    responses={**API_ERROR_RESPONSES, 404: {"model": ApiResponse[None]}, 409: {"model": ApiResponse[None]}}
)
_MAX_ROWS = 5000
_SHORTFALL_KINDS = set(AlertKind) - {AlertKind.MISSING_RECORDS}


class LegacyWageAssignment(StrictModel):
    entry_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")
    employment_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")


class LegacyWageReview(StrictModel):
    assignments: list[LegacyWageAssignment] = Field(min_length=1, max_length=50)


class LegacyWageReviewPage(StrictModel):
    entries: list[WageEntry]
    next_cursor: str | None


@router.get("/wages/employment-review", response_model=ApiResponse[LegacyWageReviewPage])
async def list_wages_for_job_review(
    request: Request,
    principal: Caller,
    cursor: Annotated[str | None, Query(pattern=r"^[a-f0-9]{64}$")] = None,
    limit: Annotated[int, Query(ge=1, le=250)] = 100,
) -> ApiResponse[LegacyWageReviewPage]:
    store = diary_store(request)
    await require_consent(store.repo, principal.user_id, Consent.WAGE_RECORDS)
    entries, next_cursor = await store.list_wages_for_job_review(principal.user_id, after=cursor, limit=limit)
    return ok(request, LegacyWageReviewPage(entries=entries, next_cursor=next_cursor))


@router.post("/wages/employment-review", response_model=ApiResponse[list[WageEntry]])
async def confirm_wage_job_review(
    request: Request, principal: Caller, body: LegacyWageReview
) -> ApiResponse[list[WageEntry]]:
    assignments = {row.entry_id: row.employment_id for row in body.assignments}
    if len(assignments) != len(body.assignments):
        raise InvalidRequest()
    store = diary_store(request)
    saved = await store.backfill_wage_jobs(principal.user_id, assignments)
    await monitor(store, principal.user_id, "wage_entry", {DEFAULT_EMPLOYMENT_ID, *assignments.values()})
    return ok(request, saved)


class InvestigateRequest(StrictModel):
    start: date
    end: date
    employment_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{8,64}$")


class LedgerFindings(StrictModel):
    ledger: LedgerResult
    findings: list[AlertView]
    model_calls: int = 0


@dataclass(slots=True)
class LedgerInputs:
    uid: str
    job: str
    start: date
    end: date
    today: date
    terms: list[EmploymentTerms]
    records: list[DiaryRecord]
    wages: list[WageEntry]

    def ledger(self) -> LedgerResult:
        compute_ledger = integration("haqmera.ledger.engine", "compute_ledger")
        return compute_ledger(
            self.uid,
            self.job,
            self.start,
            self.end,
            terms=self.terms,
            records=self.records,
            wage_entries=self.wages,
            today=self.today,
        )

    def detect(self, ledger: LedgerResult) -> list[Alert]:
        detect = integration("haqmera.monitoring.detectors", "detect")
        return detect(
            self.uid,
            self.job,
            today=self.today,
            ledger=ledger,
            terms=self.terms,
            records=self.records,
            wage_entries=self.wages,
        )


async def load_ledger_inputs(
    request: Request, principal: Caller, start: date, end: date, employment_id: str | None
) -> LedgerInputs:
    today = check_period(start, end)
    store = diary_store(request)
    user_id = principal.user_id
    job, _ = await job_ids(store.repo, principal, employment_id)
    limit = _MAX_ROWS + 1
    terms = await store.list_terms(user_id, job)
    read_start, read_end = pay_cycle_window(start, end, terms, today)
    dated, allocatable, wages = await asyncio.gather(
        store.list_records(user_id, employment_id=job, start=read_start, end=read_end, limit=limit),
        store.list_allocatable_records(user_id, job, read_start, read_end, limit=limit),
        store.repo.list_wage_entries(user_id, start=read_start, end=read_end, limit=limit),
    )
    records = list({record.record_id: record for record in dated + allocatable}.values())
    if max(len(records), len(wages)) > _MAX_ROWS:
        raise InvalidRequest()
    records, wages = await load_receipt_context(
        store.repo,
        user_id,
        job,
        records,
        wages,
        read_start,
        read_end,
        today,
        limit=_MAX_ROWS - len(wages),
        cash_records=lambda day, limit: store.list_receipt_records(user_id, job, day, limit=limit),
    )
    return LedgerInputs(user_id, job, start, end, today, terms, records, wages)


@router.get("/wages/analysis", response_model=ApiResponse[WageAnalysis])
async def wage_analysis(
    request: Request,
    principal: Caller,
    start: date,
    end: date,
    employment_id: JobQuery = None,
    granularity: Granularity = Granularity.DAY,
) -> ApiResponse[WageAnalysis]:
    analyse = integration("haqmera.ledger.analytics", "analyse")
    inputs = await load_ledger_inputs(request, principal, start, end, employment_id)
    return ok(
        request,
        analyse(
            inputs.uid,
            inputs.job,
            start,
            end,
            granularity,
            terms=inputs.terms,
            records=inputs.records,
            wage_entries=inputs.wages,
            today=inputs.today,
        ),
    )


@router.get("/wages/discrepancies", response_model=ApiResponse[LedgerFindings])
async def wage_discrepancies(
    request: Request,
    principal: Caller,
    start: date,
    end: date,
    employment_id: JobQuery = None,
) -> ApiResponse[LedgerFindings]:
    inputs = await load_ledger_inputs(request, principal, start, end, employment_id)
    store = diary_store(request)
    alerts = await store.list_alerts(
        principal.user_id, statuses={AlertStatus.ACTIVE, AlertStatus.READ}, limit=_MAX_ROWS + 1
    )
    if len(alerts) > _MAX_ROWS:
        raise InvalidRequest()
    locale = await worker_locale(store.repo, principal.user_id)
    findings = [
        render_alert_view(alert, locale)
        for alert in alerts
        if alert.employment_id == inputs.job
        and alert.kind in _SHORTFALL_KINDS
        and (alert.period_start is None or alert.period_start <= end)
        and (alert.period_end is None or alert.period_end >= start)
    ]
    return ok(request, LedgerFindings(ledger=inputs.ledger(), findings=findings))


@router.post("/wages/investigate", response_model=ApiResponse[LedgerFindings])
async def investigate_wages(
    request: Request, principal: Caller, body: InvestigateRequest
) -> ApiResponse[LedgerFindings]:
    inputs = await load_ledger_inputs(request, principal, body.start, body.end, body.employment_id)
    ledger = inputs.ledger()
    locale = await worker_locale(diary_store(request).repo, principal.user_id)
    findings = [render_alert_view(alert, locale) for alert in inputs.detect(ledger)]
    return ok(request, LedgerFindings(ledger=ledger, findings=findings))


@router.get("/employment/{employment_id}/terms", response_model=ApiResponse[list[EmploymentTerms]])
async def list_terms(
    request: Request, principal: Caller, employment_id: Phase3Id
) -> ApiResponse[list[EmploymentTerms]]:
    store = diary_store(request)
    await job_ids(store.repo, principal, employment_id)
    return ok(request, await store.list_terms(principal.user_id, employment_id))


@router.post("/employment/{employment_id}/terms", response_model=ApiResponse[EmploymentTerms], status_code=201)
async def add_terms(
    request: Request, principal: Caller, employment_id: Phase3Id, body: TermsCreate, idempotency_key: IdempotencyKey
) -> ApiResponse[EmploymentTerms]:
    if body.employment_id != employment_id or any(day not in set(Weekday) for day in body.weekly_holidays):
        raise InvalidRequest()
    if body.payday_weekday is not None and body.payday_weekday not in set(Weekday):
        raise InvalidRequest()
    store = diary_store(request)
    await job_ids(store.repo, principal, employment_id)
    terms = EmploymentTerms(
        **body.model_dump(),
        terms_id=key_digest(validate_key(idempotency_key)),
        user_id=principal.user_id,
        overtime_rule_source="worker_contract" if body.overtime_multiplier is not None else "unknown",
    )
    saved = await store.add_terms(terms)
    await monitor(store, principal.user_id, "terms_changed", {employment_id})
    return ok(request, saved)
