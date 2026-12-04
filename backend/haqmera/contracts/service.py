"""Create, edit and publish worker-owned employment contract drafts."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from functools import partial
from hashlib import sha256
from importlib import import_module
from typing import Literal
from uuid import uuid4

from anyio.to_thread import run_sync
from pydantic import ValidationError

from haqmera.config import Settings
from haqmera.contracts.versioning import check_document_size, content_hash, select_version
from haqmera.core.phase3 import ObjectStore
from haqmera.core.phase45 import RightsStore
from haqmera.ledger.engine import resolve_terms
from haqmera.runtime.errors import Conflict, InvalidRequest, NotFound
from haqmera.schemas.assistant import EmploymentProfile, Weekday
from haqmera.schemas.common import pakistan_today, utcnow
from haqmera.schemas.diary import EmploymentTerms
from haqmera.schemas.domain import WorkerProfile
from haqmera.schemas.rights import (
    Contract,
    ContractInput,
    ContractVersion,
    EvidenceAccess,
    EvidenceCategory,
    EvidenceItem,
)
from haqmera.storage.objects import user_prefix

type DocumentLanguage = Literal["ur", "en"]

DRAFT_EVIDENCE_TITLE = "Employment contract draft"

_WEEKDAYS = set(Weekday)


def _fields(data: Mapping[str, object]) -> ContractInput:
    try:
        fields = ContractInput.model_validate(data)
    except ValidationError:
        raise InvalidRequest() from None
    for field in ("worker_name", "employer_name", "job_title", "work_location", "payment_schedule"):
        if not getattr(fields, field).strip():
            raise InvalidRequest()
    if any(len(line) > 600 for line in (*fields.duties, *fields.additional_terms)):
        raise InvalidRequest()
    return fields


def _version(number: int, fields: ContractInput, language: DocumentLanguage) -> ContractVersion:
    if language not in {"ur", "en"}:
        raise InvalidRequest()
    content = fields.model_dump(mode="json")
    content["rate_pkr"] = format(fields.rate_pkr, ".2f")
    if fields.hours_per_day is not None:
        content["hours_per_day"] = format(fields.hours_per_day, ".2f")
    return ContractVersion(
        version=number,
        fields=fields,
        language=language,
        content_sha256=content_hash({"fields": content, "language": language}),
    )


def _prefill(
    user_id: str,
    employment_id: str | None,
    supplied: Mapping[str, object],
    profile: EmploymentProfile | None,
    worker_profile: WorkerProfile | None,
    terms: Sequence[EmploymentTerms],
    locale: str,
) -> ContractInput:
    from haqmera.contracts.copy import copy

    data: dict[str, object] = {}
    if worker_profile is not None and worker_profile.user_id == user_id:
        data["worker_name"] = worker_profile.display_name
    if profile is not None and (profile.user_id, profile.employment_id) == (user_id, employment_id):
        data.update(
            employer_name=profile.employer_name,
            occupation=profile.occupation,
            job_title=profile.occupation,
            work_location=", ".join(part for part in (profile.district, profile.province) if part) or None,
            pay_arrangement="piece_rate" if profile.employment_type == "piece_rate" else profile.wage_period,
            rate_pkr=profile.wage_amount_pkr,
            payment_schedule=copy(locale, profile.payment_schedule) if profile.payment_schedule else None,
            hours_per_day=profile.hours_per_day,
            start_date=profile.start_date,
        )
    try:
        on = date.fromisoformat(str(supplied.get("start_date", data.get("start_date"))))
    except ValueError:
        on = pakistan_today()
    term = resolve_terms((row for row in terms if (row.user_id, row.employment_id) == (user_id, employment_id)), on)
    if term is not None:
        data.update(pay_arrangement=term.arrangement, rate_pkr=term.rate_pkr)
        if term.standard_hours_per_day is not None:
            data["hours_per_day"] = term.standard_hours_per_day
        if term.working_days_per_week is not None:
            data["days_per_week"] = term.working_days_per_week
        if term.payday_weekday is not None:
            data["payment_schedule"] = copy(locale, "weekly_payday").format(
                day=copy(locale, term.payday_weekday) if term.payday_weekday in _WEEKDAYS else term.payday_weekday
            )
        elif term.payday_day_of_month is not None:
            data["payment_schedule"] = copy(locale, "monthly_payday").format(day=term.payday_day_of_month)
    hours = data.get("hours_per_day")
    if isinstance(hours, Decimal) and hours.as_tuple().exponent < -2 and hours != hours.quantize(Decimal("0.01")):
        data.pop("hours_per_day")
    return _fields({**{k: v for k, v in data.items() if v is not None}, **supplied})


class ContractService:
    def __init__(self, store: RightsStore, objects: ObjectStore) -> None:
        self.store = store
        self.objects = objects

    async def generate(
        self,
        user_id: str,
        fields: ContractInput | Mapping[str, object],
        *,
        language: DocumentLanguage = "ur",
        employment_id: str | None = None,
        profile: EmploymentProfile | None = None,
        worker_profile: WorkerProfile | None = None,
        terms: Sequence[EmploymentTerms] = (),
    ) -> Contract:
        if language not in {"ur", "en"}:
            raise InvalidRequest()
        supplied = fields.model_dump(exclude_unset=True) if isinstance(fields, ContractInput) else fields
        values = _prefill(user_id, employment_id, supplied, profile, worker_profile, terms, language)
        contract = Contract(
            contract_id=uuid4().hex,
            user_id=user_id,
            employment_id=employment_id,
            current_version=1,
            versions=[_version(1, values, language)],
        )
        return await self.store.create_contract(contract)

    async def get(self, user_id: str, contract_id: str) -> Contract:
        contract = await self.store.get_contract(user_id, contract_id)
        if contract is None or contract.user_id != user_id:
            raise NotFound()
        contract = self._current_link(contract)
        if contract.evidence_id is not None:
            item = await self.store.get_evidence_item(user_id, contract.evidence_id)
            selected = select_version(contract.versions, contract.current_version, None)
            if (
                item is None
                or item.user_id != user_id
                or item.status != "active"
                or item.scan_status == "infected"
                or item.storage_path != selected.pdf_path
            ):
                return contract.model_copy(update={"evidence_id": None})
        return contract

    @staticmethod
    def _current_link(contract: Contract) -> Contract:
        version = select_version(contract.versions, contract.current_version, None)
        if version.pdf_path is None and contract.evidence_id is not None:
            return contract.model_copy(update={"evidence_id": None})
        return contract

    async def list(self, user_id: str, *, limit: int = 50) -> list[Contract]:
        return [
            self._current_link(item)
            for item in await self.store.list_contracts(user_id, limit=limit)
            if item.user_id == user_id
        ]

    async def update(
        self,
        user_id: str,
        contract_id: str,
        patch: Mapping[str, object],
        *,
        base_version: int,
        language: DocumentLanguage | None = None,
    ) -> Contract:
        contract = await self.get(user_id, contract_id)
        if contract.status != "draft" or contract.current_version != base_version or len(contract.versions) >= 50:
            raise Conflict()
        if not patch and language is None:
            raise InvalidRequest()
        current = select_version(contract.versions, base_version, None)
        fields = _fields({**current.fields.model_dump(), **patch})
        version = _version(base_version + 1, fields, language or current.language)
        edited = contract.model_copy(
            update={
                "current_version": version.version,
                "versions": [*contract.versions, version],
                "evidence_id": None,
                "updated_at": utcnow(),
            }
        )
        check_document_size(edited)
        saved = await self.store.update_contract(edited, expected_version=base_version)
        return self._current_link(saved)

    async def render_pdf(self, user_id: str, contract_id: str, version: int | None = None) -> bytes:
        from haqmera.reports.legal_pdf import render_contract

        contract = await self.get(user_id, contract_id)
        selected = select_version(contract.versions, contract.current_version, version)
        return await run_sync(partial(render_contract, contract, selected), abandon_on_cancel=True)

    async def to_evidence(
        self,
        user_id: str,
        contract_id: str,
        *,
        expected_version: int | None = None,
        settings: Settings | None = None,
        request_id: str | None = None,
    ) -> EvidenceItem:
        contract = await self.get(user_id, contract_id)
        if contract.status != "draft" or (
            expected_version is not None and expected_version != contract.current_version
        ):
            raise Conflict()
        selected = select_version(contract.versions, contract.current_version, None)
        if contract.evidence_id is not None:
            existing = await self.store.get_evidence_item(user_id, contract.evidence_id)
            if (
                existing is not None
                and existing.user_id == user_id
                and existing.status == "active"
                and existing.scan_status != "infected"
                and existing.storage_path == selected.pdf_path
            ):
                return existing

        version = contract.current_version
        from haqmera.reports.legal_pdf import render_contract

        data = await run_sync(partial(render_contract, contract, selected), abandon_on_cancel=True)
        if (await self.get(user_id, contract_id)).current_version != version:
            raise Conflict()
        item = await self._upload(user_id, data, settings, request_id)
        if item.scan_status == "infected":
            raise Conflict()
        await self.store.update_contract(
            contract.model_copy(
                update={
                    "evidence_id": item.evidence_id,
                    "versions": [
                        row.model_copy(update={"pdf_path": item.storage_path}) if row.version == version else row
                        for row in contract.versions
                    ],
                    "updated_at": utcnow(),
                }
            ),
            expected_version=version,
        )
        return item

    async def _upload(
        self, user_id: str, data: bytes, settings: Settings | None, request_id: str | None
    ) -> EvidenceItem:
        try:
            module = import_module("haqmera.evidence.vault")
        except ModuleNotFoundError as exc:
            if exc.name not in {"haqmera.evidence", "haqmera.evidence.vault"}:
                raise
        else:
            if settings is not None:
                return await self._vault_upload(
                    module.EvidenceVault(self.store, self.objects, settings), user_id, data, request_id
                )

        digest = sha256(data).hexdigest()
        # A deleted item may retain its metadata. A fresh ID keeps a later upload independent of that record.
        identifier = uuid4().hex
        path = f"{user_prefix('evidence', user_id)}{identifier}"
        candidate = EvidenceItem(
            evidence_id=identifier,
            user_id=user_id,
            category=EvidenceCategory.EMPLOYMENT_CONTRACT,
            title=DRAFT_EVIDENCE_TITLE,
            content_type="application/pdf",
            size_bytes=len(data),
            sha256=digest,
            storage_path=path,
        )
        await self.objects.put(path, data, candidate.content_type)
        try:
            item, created = await self.store.put_evidence_item(candidate)
        except NotFound:
            await self.objects.delete(path)
            raise
        if not created and item.storage_path != path:
            await self.objects.delete(path)
        if created:
            await self.store.add_evidence_access(
                EvidenceAccess(
                    access_id=item.evidence_id,
                    user_id=user_id,
                    evidence_id=item.evidence_id,
                    action="upload",
                    request_id=request_id,
                )
            )
        return item

    @staticmethod
    async def _vault_upload(vault, user_id: str, data: bytes, request_id: str | None) -> EvidenceItem:
        item, _ = await vault.upload(
            user_id,
            data,
            "application/pdf",
            EvidenceCategory.EMPLOYMENT_CONTRACT,
            title=DRAFT_EVIDENCE_TITLE,
            request_id=request_id,
        )
        return item
