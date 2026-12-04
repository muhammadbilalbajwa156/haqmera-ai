"""Read-only worker assistance for rights, drafts, evidence and case tracking."""

import asyncio
import re
from datetime import date
from importlib import import_module
from typing import Any

from pydantic import TypeAdapter, ValidationError

from haqmera.agents.adk import ADKSpecialist
from haqmera.agents.help_nearby import HELP_NEARBY_TOOL, handle_help_nearby, handles_help_nearby
from haqmera.core.interfaces import AgentDeps
from haqmera.core.localization import locale_of
from haqmera.core.phase45 import RightsStore
from haqmera.legal.answer import answer_rights_question, question_date, render_rights_answer
from haqmera.legal.jurisdiction import jurisdictions_in_question
from haqmera.legal.library.service import render_library_message, search_for_rights_agent
from haqmera.rights_copy import rights_text
from haqmera.runtime.errors import Forbidden, InvalidRequest, NotFound, Unavailable
from haqmera.schemas.common import ExecutionStatus, Intent, Language
from haqmera.schemas.envelope import AgentResult, NextAction, TaskEnvelope
from haqmera.schemas.rights import ClaimKind, ContractInput, Jurisdiction, LegalTopic, VerificationStatus
from haqmera.security.consent import Consent, require_consent
from haqmera.tools.number_parser import grounded_span, normalize_text, parse_amount

RIGHTS_INTENTS = [
    Intent.LABOUR_RIGHTS,
    Intent.EMPLOYMENT_CONTRACT,
    Intent.EVIDENCE_UPLOAD,
    Intent.EVIDENCE_ANALYSIS,
    Intent.COMPLAINT_PREPARATION,
    Intent.COMPLAINT_TRACKING,
    Intent.SUPPORT_CENTRE_SEARCH,
    Intent.NAVIGATION,
]
RIGHTS_TOOLS = {
    Intent.LABOUR_RIGHTS: ("search_legal_provisions", "search_legal_library"),
    Intent.EVIDENCE_ANALYSIS: ("list_extractions",),
    Intent.COMPLAINT_TRACKING: ("list_cases", "list_complaints", "get_case", "get_complaint"),
    Intent.SUPPORT_CENTRE_SEARCH: ("list_authorities", HELP_NEARBY_TOOL),
    Intent.NAVIGATION: ("list_authorities", HELP_NEARBY_TOOL),
}
CONTRACT_REQUIRED = tuple(name for name, field in ContractInput.model_fields.items() if field.is_required())
_CONTRACT_FIELDS = {
    name: TypeAdapter(field.rebuild_annotation())
    for name, field in ContractInput.model_fields.items()
    if name in {*CONTRACT_REQUIRED, "occupation", "hours_per_day", "days_per_week"}
}
_PAY_TERMS = {
    "daily": ("daily", "rozana", "dihari", "روزانہ", "دیہاڑی"),
    "hourly": ("hourly", "per hour", "fi ghanta", "فی گھنٹہ", "گھنٹے دا"),
    "weekly": ("weekly", "haftawar", "hafta waar", "ہفتہ وار", "ہفتے دا"),
    "monthly": ("monthly", "mahana", "mahina", "ماہانہ", "مہینے دا"),
    "piece_rate": ("piece_rate", "piece rate", "per piece", "fi piece", "فی پیس"),
}
_CASE_ID = re.compile(r"[A-Za-z0-9_.:-]{3,80}\Z")
_LABEL = re.compile(r"(?:^|[\n;])\s*([a-z_]+)\s*[:=]\s*([^;\n]+)", re.IGNORECASE)
_REQUEST_TO_REVIEW = re.compile(
    r"\b(?:explain|translate|interpret|review|read|parh|samjha\w*|سمجھائیں|سمجھا\w*|پڑھیں|پڑھو|سمجھاؤ)\b"
)
_SENSITIVE_IDENTIFIER = re.compile(r"(?<!\d)\d{5}[- ]?\d{7}[- ]?\d(?!\d)|(?<!\d)\+?\d(?:[ -]?\d){9,}(?!\d)")


class _EmptyRegistry:
    """Allow standalone execution before the curated registry lands."""

    def search(self, _query, **_filters):
        return []

    def authorities(self, **_filters):
        return []


def _integration(module: str, name: str):
    try:
        return getattr(import_module(module), name)
    except ModuleNotFoundError as exc:
        if exc.name is None or not (module == exc.name or module.startswith(f"{exc.name}.")):
            raise
        return None


def _registry(deps: AgentDeps):
    if (registry := deps.extras.get("legal_registry")) is not None:
        return registry
    load = _integration("haqmera.legal.registry", "load_registry")
    return load() if load is not None else _EmptyRegistry()


def _jurisdiction(task: TaskEnvelope) -> Jurisdiction | None:
    province = task.context.get("worker_context", {}).get("province")
    from_province = _integration("haqmera.legal.jurisdiction", "jurisdiction_for_province")
    if from_province is not None:
        return from_province(province)
    try:
        return Jurisdiction(normalize_text(province)) if isinstance(province, str) else None
    except ValueError:
        return None


def _store(_task: TaskEnvelope, deps: AgentDeps) -> RightsStore:
    if (store := deps.extras.get("rights_store")) is not None:
        return store
    build = _integration("haqmera.storage.rights_store", "build_rights_store")
    if build is None:
        raise Unavailable()
    return build(getattr(deps.repo, "diary_backend", deps.repo))


def _slot_id(task: TaskEnvelope, field: str) -> str | None:
    if not task.context.get("explicit_action") or field not in task.extracted_slots:
        return None
    value = task.extracted_slots[field]
    if not isinstance(value, str) or _CASE_ID.fullmatch(value) is None or value in {".", ".."}:
        raise InvalidRequest()
    return value


def _action(key: str, path: str, method: str = "GET", **data: Any) -> dict[str, Any]:
    return {"key": key, "path": path, "method": method, **data}


def _contract_fields(values: dict[str, Any]) -> dict[str, Any]:
    clean = {}
    for name, adapter in _CONTRACT_FIELDS.items():
        value = values.get(name)
        if isinstance(value, str):
            value = value.strip()
            if not value or (_SENSITIVE_IDENTIFIER.search(value) and name not in {"rate_pkr", "start_date"}):
                continue
        if name == "rate_pkr" and isinstance(value, str):
            value = parse_amount(value)
        if name == "pay_arrangement" and isinstance(value, str):
            key = normalize_text(value)
            value = next((term for term, variants in _PAY_TERMS.items() if key in variants), None)
        if name == "start_date" and isinstance(value, str):
            try:
                value = date.fromisoformat(normalize_text(value))
            except ValueError:
                continue
        if value is None or isinstance(value, (float, bool)):
            continue
        try:
            clean[name] = adapter.dump_python(adapter.validate_python(value), mode="json")
        except ValidationError:
            continue
    return clean


def contract_draft(task: TaskEnvelope) -> tuple[dict[str, Any], list[str]]:
    text = task.untrusted_input.strip()
    slots = task.extracted_slots
    if task.context.get("explicit_action"):
        provided = slots.get("fields", {})
        provided = {**slots, **provided} if isinstance(provided, dict) else slots
    else:
        provided = {
            name: value for name, value in slots.items() if isinstance(value, str) and grounded_span(value, text)
        }
        provided.update({name.lower(): value.strip() for name, value in _LABEL.findall(text)})
    followup = task.context.get("contract_followup")
    if followup and not any(field in _CONTRACT_FIELDS for field in provided):
        provided[followup] = text
    fields = _contract_fields(
        {**task.context.get("contract_prefill", {}), **task.context.get("contract_fields", {}), **provided}
    )
    return fields, [name for name in CONTRACT_REQUIRED if name not in fields]


class RightsResolutionAgent(ADKSpecialist):
    def _result(self, task: TaskEnvelope, key: str, **kwargs: Any) -> AgentResult:
        return AgentResult(
            agent=self.name,
            intent=task.primary_intent,
            user_message=rights_text(locale_of(task), key, **kwargs.pop("copy_values", {})),
            status=kwargs.pop("status", ExecutionStatus.SUCCESS),
            **kwargs,
        )

    async def execute(self, task: TaskEnvelope, deps: AgentDeps) -> AgentResult:
        ctx = deps.extras.get("execution_context")
        if ctx is not None and ctx.principal.user_id != task.user_id:
            raise Forbidden()
        intent = task.primary_intent
        if intent == Intent.LABOUR_RIGHTS:
            return await self._answer(task, deps)
        if intent == Intent.EMPLOYMENT_CONTRACT:
            return self._contract(task)
        if intent == Intent.EVIDENCE_UPLOAD:
            return self._result(
                task,
                "vault",
                data={"actions": [_action("open_evidence_vault", "/evidence")]},
            )
        if intent == Intent.EVIDENCE_ANALYSIS:
            return await self._evidence(task, deps)
        if intent == Intent.COMPLAINT_PREPARATION:
            return self._result(
                task,
                "complaint",
                data={"actions": self._complaint_actions(task)},
            )
        if intent == Intent.COMPLAINT_TRACKING:
            return await self._tracking(task, deps)
        if handles_help_nearby(task):
            return await handle_help_nearby(task, deps)
        return self._support(task, deps)

    async def _answer(self, task: TaskEnvelope, deps: AgentDeps) -> AgentResult:
        question = task.untrusted_input
        if not question:
            return self._result(
                task,
                "question",
                status=ExecutionStatus.NEEDS_CLARIFICATION,
                next_action=NextAction.PROVIDE_INFO,
                missing_information=["question"],
            )
        deps.tool_counter.charge_tool("search_legal_provisions")
        locale = locale_of(task)
        answer = await answer_rights_question(
            deps.llm,
            question,
            language=locale,
            jurisdiction=_jurisdiction(task),
            user_context=task.context.get("worker_context"),
            registry=_registry(deps),
            ctx=deps.extras.get("execution_context"),
        )
        library = None
        if (
            answer.jurisdiction in {None, Jurisdiction.PUNJAB}
            and len(jurisdictions_in_question(question)) < 2
            and not question_date(question)[0]
            and not any(claim.kind == ClaimKind.VERIFIED_PROVISION for claim in answer.claims)
        ):
            library = await search_for_rights_agent(
                question,
                language=locale.key,
                jurisdiction=answer.jurisdiction,
                ctx=deps.extras.get("execution_context"),
                charge_tool=deps.tool_counter.charge_tool,
            )
        data = {"answer": answer.model_dump(mode="json")}
        if library is not None:
            data["library"] = library.model_dump(mode="json")
        return AgentResult(
            agent=self.name,
            intent=task.primary_intent,
            status=ExecutionStatus.SUCCESS,
            user_message=render_library_message(library) if library else render_rights_answer(answer, locale),
            data=data,
        )

    def _contract(self, task: TaskEnvelope) -> AgentResult:
        locale = locale_of(task)
        if task.context.get("contract_followup") == "cancel":
            return self._result(task, "contract_cancel")
        if _REQUEST_TO_REVIEW.search(normalize_text(task.untrusted_input)) and not task.context.get(
            "contract_followup"
        ):
            return self._result(
                task,
                "contract_review",
                data={
                    "actions": [_action("open_contracts", "/contracts"), _action("open_evidence_vault", "/evidence")]
                },
            )
        fields, missing = contract_draft(task)
        language = Language.ENGLISH if locale.language == Language.ENGLISH else Language.URDU
        body = {"fields": fields, "language": language.value}
        if (job := task.context.get("contract_employment_id")) is not None:
            body["employment_id"] = job
        if missing:
            return self._result(
                task,
                "contract_ask",
                copy_values={"field": rights_text(locale, missing[0])},
                status=ExecutionStatus.NEEDS_CLARIFICATION,
                next_action=NextAction.PROVIDE_INFO,
                missing_information=missing,
                data={
                    "draft": body,
                    "actions": [
                        _action(
                            "provide_contract_fields",
                            "/agent/message",
                            "POST",
                            label=rights_text(locale, "contract_input"),
                            body={
                                "action": Intent.EMPLOYMENT_CONTRACT.value,
                                "action_payload": {"fields": fields},
                            },
                        ),
                    ],
                },
            )
        body["fields"] = ContractInput.model_validate(fields).model_dump(mode="json", exclude_none=True)
        return self._result(
            task,
            "contract_ready",
            data={
                "draft": body,
                "actions": [
                    _action("review_contract", "/contracts/generate", "POST", body=body, requires_confirmation=True)
                ],
            },
        )

    async def _evidence(self, task: TaskEnvelope, deps: AgentDeps) -> AgentResult:
        await require_consent(deps.repo, task.user_id, Consent.WAGE_RECORDS)
        evidence_id = _slot_id(task, "evidence_id")
        deps.tool_counter.charge_tool("list_extractions")
        rows = await _store(task, deps).list_extractions(task.user_id, evidence_id=evidence_id)
        pending = [
            {
                "extraction_id": row.extraction_id,
                "evidence_id": row.evidence_id,
                "fields": [
                    field.model_dump(mode="json", include={"name", "value", "confidence", "readable"})
                    for field in row.fields
                    if field.review == "proposed"
                ],
                "warnings": row.warnings,
            }
            for row in rows
            if row.user_id == task.user_id
            and row.status == "proposed"
            and (evidence_id is None or evidence_id == row.evidence_id)
            and any(field.review == "proposed" for field in row.fields)
        ][:20]
        return self._result(
            task,
            "extraction_review" if pending else "extraction_empty",
            data={"extractions": pending, "actions": [_action("review_evidence", "/evidence")]},
        )

    @staticmethod
    def _complaint_actions(task: TaskEnvelope) -> list[dict[str, Any]]:
        locale = locale_of(task)
        return [
            _action(
                "investigate_complaint", "/complaints/investigate", "POST", label=rights_text(locale, "investigate")
            ),
            _action("generate_complaint", "/complaints/generate", "POST", label=rights_text(locale, "generate")),
            _action("review_complaint", "/complaints", label=rights_text(locale, "review")),
        ]

    async def _tracking(self, task: TaskEnvelope, deps: AgentDeps) -> AgentResult:
        case_id, complaint_id = _slot_id(task, "case_id"), _slot_id(task, "complaint_id")
        store = _store(task, deps)
        uid = task.user_id

        async def cases():
            if case_id is not None:
                deps.tool_counter.charge_tool("get_case")
                row = await store.get_case(uid, case_id)
                if row is None or row.user_id != uid or row.case_id != case_id:
                    raise NotFound()
                return [row]
            deps.tool_counter.charge_tool("list_cases")
            return await store.list_cases(uid, limit=20)

        async def complaints():
            if complaint_id is not None:
                deps.tool_counter.charge_tool("get_complaint")
                row = await store.get_complaint(uid, complaint_id)
                if row is None or row.user_id != uid or row.complaint_id != complaint_id:
                    raise NotFound()
                return [row]
            deps.tool_counter.charge_tool("list_complaints")
            return await store.list_complaints(uid, limit=20)

        case_rows = await cases() if case_id is not None else []
        complaint_rows = await complaints() if complaint_id is not None else []
        if case_id is None and complaint_id is None:
            case_rows, complaint_rows = await asyncio.gather(cases(), complaints())
        case_items = [
            item.model_dump(
                mode="json",
                include={
                    "case_id",
                    "complaint_id",
                    "internal_status",
                    "external_status",
                    "external_status_source",
                    "official_reference",
                    "updated_at",
                },
            )
            for item in case_rows
            if item.user_id == uid
        ]
        complaint_items = [
            item.model_dump(
                mode="json", include={"complaint_id", "case_id", "status", "official_reference", "updated_at"}
            )
            for item in complaint_rows
            if item.user_id == uid
        ]
        return self._result(
            task,
            "tracking" if case_items or complaint_items else "tracking_empty",
            data={
                "cases": case_items,
                "complaints": complaint_items,
                "actions": [_action("open_cases", "/cases"), _action("open_complaints", "/complaints")],
            },
        )

    def _support(self, task: TaskEnvelope, deps: AgentDeps) -> AgentResult:
        deps.tool_counter.charge_tool("list_authorities")
        registry = _registry(deps)
        jurisdiction = _jurisdiction(task)
        jurisdictions = tuple(dict.fromkeys((jurisdiction or Jurisdiction.FEDERAL, Jurisdiction.FEDERAL)))
        try:
            topic = LegalTopic(task.extracted_slots.get("topic")) if task.context.get("explicit_action") else None
        except ValueError:
            topic = None
        referrals = {}
        for region in jurisdictions:
            for row in registry.authorities(jurisdiction=region, topic=topic, verified_only=True):
                if (
                    row.jurisdiction == region
                    and row.verification_status == VerificationStatus.VERIFIED
                    and row.source_url
                    and row.last_verified
                    and (topic is None or topic in row.topics)
                ):
                    referrals[row.authority_id] = row
        key = "referrals" if referrals else "referrals_empty"
        if task.primary_intent == Intent.NAVIGATION and referrals:
            key = "navigation"
        return self._result(
            task,
            key,
            data={
                "referrals": [item.model_dump(mode="json") for item in list(referrals.values())[:10]],
                "actions": [_action("open_protection_resources", "/protection/resources")],
            },
        )
