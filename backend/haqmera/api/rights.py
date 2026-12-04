"""Authenticated access to legal sources, employment assessments and worker protection."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, Request

from haqmera.api.contracts import DocumentId
from haqmera.api.errors import API_ERROR_RESPONSES
from haqmera.api.ledger_api import InvestigateRequest, load_ledger_inputs
from haqmera.api.phase3_common import integration, worker_locale
from haqmera.api.routes import Caller, ok, services
from haqmera.core.localization import Locale
from haqmera.core.phase45 import RightsStore
from haqmera.legal.assessment import assess_complete_employment
from haqmera.legal.copy import render_copy
from haqmera.legal.protection import assess_protection
from haqmera.legal.registry import load_registry
from haqmera.runtime.errors import InvalidRequest, NotFound
from haqmera.schemas.assistant import EmploymentProfile
from haqmera.schemas.common import ApiResponse, Language, Script, StrictModel, pakistan_today
from haqmera.schemas.domain import WorkerProfile
from haqmera.schemas.rights import (
    Authority,
    EmploymentAssessment,
    Jurisdiction,
    LegalSource,
    LegalTopic,
    MinimumWage,
    ProtectionAssessment,
    ProtectionInput,
    RetrievedProvision,
)
from haqmera.security.consent import Consent, allows, require_consent

router = APIRouter(responses={**API_ERROR_RESPONSES, 404: {"model": ApiResponse[None]}})
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


class LegalPage[T](StrictModel):
    items: list[T]
    next_offset: int | None = None


def _page[T](items: list[T], offset: int, limit: int) -> LegalPage[T]:
    end = offset + limit
    return LegalPage(items=items[offset:end], next_offset=end if end < len(items) else None)


class RightsCheckRequest(InvestigateRequest):
    language: Language | None = None
    script: Script | None = None


class RightsCheckView(EmploymentAssessment):
    locale: str
    concern_text: dict[str, str]
    missing_text: dict[str, str]
    next_action_text: dict[str, str]


class ProtectionRequest(ProtectionInput):
    script: Script | None = None
    debt_used_to_compel_work: bool | None = None


class ProtectionView(ProtectionAssessment):
    locale: str
    question_text: dict[str, str]
    option_text: dict[str, str]
    documentation_tip_text: dict[str, str]


def _review_date(day: date | None) -> date:
    today = pakistan_today()
    if day is not None and day > today:
        raise InvalidRequest()
    return day or today


async def _locale(request: Request, principal: Caller, language: Language | None, script: Script | None) -> Locale:
    if language is not None and script is not None:
        return Locale(language, script)
    prefs = await worker_locale(services(request).repo, principal.user_id)
    return Locale(language or prefs.language, script or prefs.script)


def _copy(locale: Locale, keys: list[str]) -> dict[str, str]:
    return {key: render_copy(locale, key) for key in keys}


@router.get("/rights", response_model=ApiResponse[LegalPage[RetrievedProvision]])
async def list_rights(
    request: Request,
    principal: Caller,
    q: Annotated[str, Query(max_length=400)] = "",
    jurisdiction: Jurisdiction | None = None,
    topic: LegalTopic | None = None,
    on_date: date | None = None,
    limit: Limit = 20,
    offset: Offset = 0,
) -> ApiResponse[LegalPage[RetrievedProvision]]:
    _review_date(on_date)
    topics = [topic] if topic else (list(LegalTopic) if not q.strip() else None)
    rows = load_registry().search(
        q,
        jurisdictions=[jurisdiction] if jurisdiction else [],
        topics=topics,
        on_date=on_date,
        limit=offset + limit + 1,
    )
    return ok(request, _page(rows, offset, limit))


@router.get("/rights/sources", response_model=ApiResponse[LegalPage[LegalSource]])
async def list_rights_sources(
    request: Request,
    principal: Caller,
    jurisdiction: Jurisdiction | None = None,
    include_unverified: bool = False,
    limit: Limit = 20,
    offset: Offset = 0,
) -> ApiResponse[LegalPage[LegalSource]]:
    rows = load_registry().sources(jurisdiction=jurisdiction, include_unverified=include_unverified)
    return ok(request, _page(rows, offset, limit))


@router.get("/rights/minimum-wage", response_model=ApiResponse[MinimumWage | None])
async def get_minimum_wage(
    request: Request,
    principal: Caller,
    jurisdiction: Jurisdiction,
    on_date: date | None = None,
) -> ApiResponse[MinimumWage | None]:
    return ok(request, load_registry().minimum_wage(jurisdiction, _review_date(on_date)))


def _rights_store(request: Request) -> RightsStore:
    build = integration("haqmera.storage.rights_store", "build_rights_store")
    return build(services(request).repo)


async def _job_profile(request: Request, principal: Caller, job: str) -> EmploymentProfile | None:
    repo = services(request).repo
    uid = principal.user_id
    for collection in ("employment", "archived_employment"):
        row = await repo.get_doc(uid, collection, job)
        if row is not None and (row.get("user_id"), row.get("employment_id")) == (uid, job):
            return EmploymentProfile.model_validate(row)
    return None


async def _check_rights(
    request: Request, principal: Caller, body: RightsCheckRequest, *, save: bool
) -> ApiResponse[RightsCheckView]:
    uid = principal.user_id
    repo = services(request).repo
    await require_consent(repo, uid, Consent.WAGE_RECORDS)
    inputs = await load_ledger_inputs(request, principal, body.start, body.end, body.employment_id)
    worker: WorkerProfile | None = await repo.get_profile(uid)
    profile = await _job_profile(request, principal, inputs.job) if allows(worker, Consent.EMPLOYMENT_DETAILS) else None
    registry = load_registry()
    assessment = assess_complete_employment(
        uid,
        inputs.job,
        inputs.start,
        inputs.end,
        profile=profile,
        terms=inputs.terms,
        ledger=inputs.ledger(),
        records=inputs.records,
        wage_entries=inputs.wages,
        registry=registry,
        today=inputs.today,
    )
    if save:
        await _rights_store(request).put_assessment(assessment)
    return ok(request, _assessment_view(assessment, await _locale(request, principal, body.language, body.script)))


def _assessment_view(assessment: EmploymentAssessment, locale: Locale) -> RightsCheckView:
    return RightsCheckView(
        **assessment.model_dump(),
        locale=locale.key,
        concern_text={c.concern_id: render_copy(locale, c.message_key, **c.params) for c in assessment.concerns},
        missing_text=_copy(locale, assessment.missing),
        next_action_text=_copy(locale, assessment.next_actions),
    )


@router.get("/rights/check", response_model=ApiResponse[RightsCheckView])
async def preview_rights(
    request: Request, principal: Caller, query: Annotated[RightsCheckRequest, Query()]
) -> ApiResponse[RightsCheckView]:
    """Preview a check without saving an investigation input."""
    return await _check_rights(request, principal, query, save=False)


@router.post("/rights/check", response_model=ApiResponse[RightsCheckView])
async def check_rights(request: Request, principal: Caller, body: RightsCheckRequest) -> ApiResponse[RightsCheckView]:
    """Save an assessment that can be referenced by an investigation."""
    return await _check_rights(request, principal, body, save=True)


@router.get("/rights/check/{assessment_id}", response_model=ApiResponse[RightsCheckView])
async def get_assessment(
    request: Request,
    principal: Caller,
    assessment_id: DocumentId,
    language: Language | None = None,
    script: Script | None = None,
) -> ApiResponse[RightsCheckView]:
    uid = principal.user_id
    repo = services(request).repo
    await require_consent(repo, uid, Consent.WAGE_RECORDS)
    assessment = await _rights_store(request).get_assessment(uid, assessment_id)
    if assessment is None or assessment.user_id != uid:
        raise NotFound()
    return ok(request, _assessment_view(assessment, await _locale(request, principal, language, script)))


@router.get("/protection/resources", response_model=ApiResponse[LegalPage[Authority]])
async def list_protection_resources(
    request: Request,
    principal: Caller,
    jurisdiction: Jurisdiction | None = None,
    topic: LegalTopic | None = None,
    limit: Limit = 20,
    offset: Offset = 0,
) -> ApiResponse[LegalPage[Authority]]:
    rows = load_registry().authorities(jurisdiction=jurisdiction, topic=topic)
    return ok(request, _page(rows, offset, limit))


@router.post("/protection/assess", response_model=ApiResponse[ProtectionView])
async def check_protection(request: Request, principal: Caller, body: ProtectionRequest) -> ApiResponse[ProtectionView]:
    language = body.language if "language" in body.model_fields_set else None
    locale = await _locale(request, principal, language, body.script)
    assessment = assess_protection(
        body, registry=load_registry(), debt_used_to_compel_work=body.debt_used_to_compel_work
    )
    return ok(
        request,
        ProtectionView(
            **assessment.model_dump(),
            locale=locale.key,
            question_text=_copy(locale, assessment.questions),
            option_text=_copy(locale, assessment.options),
            documentation_tip_text=_copy(locale, assessment.documentation_tips),
        ),
    )
