"""Local test adapters and synthetic worker records."""

from datetime import UTC, date, datetime
from decimal import Decimal
from types import ModuleType

from haqmera.ledger.engine import compute_ledger
from haqmera.runtime.errors import Conflict, NotFound
from haqmera.schemas.diary import DiaryRecord, EmploymentTerms, PayArrangement
from haqmera.schemas.rights import (
    Authority,
    EvidenceCategory,
    EvidenceItem,
    Jurisdiction,
    LegalTopic,
    VerificationStatus,
)
from haqmera.storage.local import LocalDevRepository
from haqmera.storage.rights_store import BackendRightsStore

USER = "document-test-worker"
OTHER = "document-test-other"
JOB = "primary-job"
DAY = date(2026, 10, 15)
AT = datetime(2026, 10, 15, 10, tzinfo=UTC)
AUTHORITY = "fixture-authority"
EVIDENCE = "fixture-evidence"
UNVERIFIED = "unverified-fixture"
CONTRACT_FIELDS = {
    "worker_name": "Sample Worker",
    "employer_name": "Sample Workplace",
    "job_title": "Packer",
    "work_location": "Sample work site",
    "pay_arrangement": "daily",
    "rate_pkr": "1250.00",
    "payment_schedule": "Daily after work",
    "hours_per_day": "8",
    "days_per_week": 5,
    "start_date": DAY.isoformat(),
    "duties": ["Packing items"],
}


class MemoryRightsStore(BackendRightsStore):
    """In-memory implementation of the RightsStore methods exercised by documents."""

    def __init__(self):
        super().__init__(LocalDevRepository())
        self.assessments = {}
        self.contracts = {}
        self.investigations = {}
        self.evidence = {}
        self.extractions = {}

    async def create_contract(self, contract):
        self.contracts[contract.user_id, contract.contract_id] = contract
        return contract

    async def update_contract(self, contract, *, expected_version):
        old = self.contracts[contract.user_id, contract.contract_id]
        if old.current_version != expected_version:
            raise Conflict()
        self.contracts[contract.user_id, contract.contract_id] = contract
        return contract

    async def get_contract(self, user_id, contract_id):
        return self.contracts.get((user_id, contract_id))

    async def list_contracts(self, user_id, *, limit=50):
        return self._owned(self.contracts, user_id, limit)

    async def put_investigation(self, investigation):
        self.investigations[investigation.user_id, investigation.investigation_id] = investigation

    async def get_investigation(self, user_id, investigation_id):
        return self.investigations.get((user_id, investigation_id))

    async def get_assessment(self, user_id, assessment_id):
        return self.assessments.get((user_id, assessment_id))

    async def put_evidence_item(self, item):
        for old in self._owned(self.evidence, item.user_id):
            if old.status == "active" and old.sha256 == item.sha256:
                return old, False
        self.evidence[item.user_id, item.evidence_id] = item
        return item, True

    async def get_evidence_item(self, user_id, evidence_id):
        return self.evidence.get((user_id, evidence_id))

    async def list_evidence_items(self, user_id, *, category=None, include_deleted=False, limit=100):
        return [
            item
            for item in self._owned(self.evidence, user_id)
            if (category is None or item.category == category) and (include_deleted or item.status == "active")
        ][:limit]

    async def list_extractions(self, user_id, *, evidence_id=None):
        return [
            item
            for item in self._owned(self.extractions, user_id)
            if evidence_id is None or evidence_id == item.evidence_id
        ]

    async def add_evidence_access(self, access):
        pass

    async def _require_complaint_evidence(self, tx, uid, identifiers):
        for identifier in identifiers:
            item = await self.get_evidence_item(uid, identifier)
            if item is None or item.status != "active" or item.scan_status == "infected":
                raise NotFound()

    @property
    def complaints(self):
        return self.repo._users.get(USER, {}).get("complaints", {})

    @property
    def handoffs(self):
        return self.repo._users.get(USER, {}).get("handoffs", {})

    @property
    def audit(self):
        return self.repo._users.get(USER, {}).get("audit", {})

    @staticmethod
    def _owned(rows, user_id, limit=None):
        return [value for (uid, _), value in rows.items() if uid == user_id][:limit]


class FixtureRegistry:
    def __init__(self):
        # Reserved .invalid names are fixtures for the renderer and workflow. Nothing is contacted.
        self.values = {
            AUTHORITY: Authority(
                authority_id=AUTHORITY,
                name="Sample authority",
                jurisdiction=Jurisdiction.PUNJAB,
                topics=[LegalTopic.WAGE_PAYMENT],
                kind="labour_department",
                portal_url="https://portal.invalid/",
                source_url="https://source.invalid/",
                verification_status=VerificationStatus.VERIFIED,
                last_verified=DAY,
                required_documents=["Fixture supporting record"],
            ),
            UNVERIFIED: Authority(
                authority_id=UNVERIFIED,
                name="Unverified fixture",
                jurisdiction=Jurisdiction.PUNJAB,
                topics=[LegalTopic.WAGE_PAYMENT],
                kind="labour_department",
                verification_status=VerificationStatus.UNVERIFIED,
            ),
        }
        self.citations = {}
        self.provisions = []

    def get_authority(self, authority_id):
        return self.values.get(authority_id)

    def authorities(self, *, jurisdiction=None, topic=None, verified_only=True):
        return [
            row
            for row in self.values.values()
            if (jurisdiction is None or row.jurisdiction == jurisdiction)
            and (topic is None or topic in row.topics)
            and (not verified_only or row.verification_status == VerificationStatus.VERIFIED)
        ]

    def search(self, query, *, jurisdictions, topics=None, on_date=None, limit=5):
        return self.provisions[:limit]

    def get_source(self, source_id):
        return self.citations.get(source_id)


def module(name, **values):
    result = ModuleType(name)
    vars(result).update(values)
    return result


def evidence(**changes):
    return EvidenceItem.model_validate(
        {
            "evidence_id": EVIDENCE,
            "user_id": USER,
            "category": EvidenceCategory.SALARY_RECEIPT,
            "content_type": "application/pdf",
            "size_bytes": 1024,
            "sha256": "ab" * 32,
            "storage_path": f"evidence/{USER}/{EVIDENCE}",
            "linked_record_ids": ["payment-1"],
            "created_at": AT,
            **changes,
        }
    )


def terms(**changes):
    return EmploymentTerms.model_validate(
        {
            "terms_id": "terms-001",
            "user_id": USER,
            "employment_id": JOB,
            "effective_from": DAY,
            "arrangement": PayArrangement.DAILY,
            "rate_pkr": Decimal("1250"),
            "standard_hours_per_day": Decimal("8"),
            "working_days_per_week": 5,
            "created_at": AT,
            **changes,
        }
    )


def record(record_id, kind, **changes):
    return DiaryRecord.model_validate(
        {
            "record_id": record_id,
            "user_id": USER,
            "employment_id": JOB,
            "kind": kind,
            "work_date": DAY,
            "idempotency_key": record_id,
            "created_at": AT,
            "updated_at": AT,
            **changes,
        }
    )


def ledger(*, payments=True, with_terms=True):
    records = [record("attendance-1", "work_day", hours_worked="8")]
    if payments:
        records.append(record("payment-1", "payment", amount_pkr="800.25"))
    return compute_ledger(
        USER, JOB, DAY, DAY, terms=[terms()] if with_terms else [], records=records, wage_entries=[], today=DAY
    )
