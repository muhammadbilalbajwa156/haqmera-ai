from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

from haqmera.schemas.common import utcnow
from haqmera.schemas.rights import (
    Complaint,
    ComplaintApproval,
    ComplaintContent,
    ComplaintStatus,
    ComplaintVersion,
    EvidenceCategory,
    EvidenceItem,
    IssueCategory,
)
from haqmera.security.dev_tokens import mint_token
from haqmera.storage.objects import user_prefix

UID = "vault-worker-one"
OTHER = "vault-worker-two"
SECRET = uuid4().hex
PREFIX = "/api/v1"


def pdf(payload=b"Fixture", *, catalog_extra=b""):
    data = bytearray(b"%PDF-1.7\n% " + payload + b"\n")
    offsets = [0]
    for obj in (
        b"<< /Type /Catalog /Pages 2 0 R " + catalog_extra + b" >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>",
    ):
        index = len(offsets)
        offsets.append(len(data))
        data.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(data)
    data.extend(b"xref\n0 4\n0000000000 65535 f \n")
    for offset in offsets[1:]:
        data.extend(f"{offset:010d} 00000 n \n".encode())
    data.extend(f"trailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n{xref:08d}\n%%EOF\n".encode())
    return bytes(data)


PDF = pdf()


def auth(uid=UID):
    return {"Authorization": f"Bearer {mint_token(uid, SECRET)}"}


def grant(client, uid=UID, enabled=True):
    response = client.patch(
        f"{PREFIX}/profile/consents",
        json={"consents": {"store_wage_records": enabled}},
        headers=auth(uid),
    )
    assert response.status_code == 200, response.text


def upload(
    client,
    uid=UID,
    *,
    data=PDF,
    kind="application/pdf",
    category="salary_receipt",
    key=None,
    path="/evidence/upload",
    legacy=False,
):
    return client.post(
        f"{PREFIX}{path}",
        files={"file": ("attachment", data, kind)},
        data={"kind" if legacy else "category": category} if category else {},
        headers={**auth(uid), "Idempotency-Key": key or uuid4().hex},
    )


def evidence(uid, *, eid=None, data=PDF):
    eid = eid or uuid4().hex
    return EvidenceItem(
        user_id=uid,
        evidence_id=eid,
        sha256=sha256(data).hexdigest(),
        storage_path=f"{user_prefix('evidence', uid)}{eid}",
        category=EvidenceCategory.DOCUMENT,
        content_type="application/pdf",
        size_bytes=len(data),
    )


def complaint(uid, *, status=ComplaintStatus.APPROVED, evidence_ids=(), key=None, age=0):
    now = utcnow() - timedelta(days=age)
    content = ComplaintContent(
        language="en",
        worker_name="Worker",
        employer_name="Employer",
        issue=IssueCategory.UNPAID_WAGES,
        description="Recorded pay concern",
        requested_resolution="Review payment records",
        evidence_ids=list(evidence_ids),
    )
    digest = sha256(content.model_dump_json().encode()).hexdigest()
    return Complaint(
        complaint_id=uuid4().hex,
        user_id=uid,
        status=status,
        current_version=1,
        versions=[ComplaintVersion(version=1, content=content, content_sha256=digest, created_at=now)],
        approval=ComplaintApproval(version=1, content_sha256=digest, approved_at=now)
        if status == ComplaintStatus.APPROVED
        else None,
        idempotency_key=key,
        created_at=now,
        updated_at=now,
    )


def contract(uid, *, pdf_path=None):
    from datetime import date
    from decimal import Decimal

    from haqmera.schemas.rights import Contract, ContractInput, ContractVersion

    terms = ContractInput(
        worker_name="Worker",
        employer_name="Employer",
        job_title="Work",
        work_location="Worker location",
        pay_arrangement="daily",
        rate_pkr=Decimal("150.00"),
        payment_schedule="Agreed day",
        start_date=date(2026, 11, 30),
    )
    version = ContractVersion(
        version=1,
        fields=terms,
        content_sha256=sha256(terms.model_dump_json().encode()).hexdigest(),
        language="en",
        pdf_path=pdf_path,
    )
    return Contract(contract_id=uuid4().hex, user_id=uid, current_version=1, versions=[version])
