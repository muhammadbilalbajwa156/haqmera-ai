from io import BytesIO
from zipfile import ZipFile

from haqmera.cases.service import CaseService
from haqmera.schemas.common import pakistan_today
from haqmera.schemas.rights import EmploymentAssessment, EvidenceExtraction, HandoffEvent, Investigation
from haqmera.storage.collections import PHASE45_COLLECTIONS
from haqmera.storage.objects import user_prefix
from haqmera.storage.rights_store import build_rights_store
from tests_p45.documents.support import CONTRACT_FIELDS
from tests_p45.vault.fixtures import app as app
from tests_p45.vault.support import OTHER, PDF, PREFIX, UID, auth, complaint, contract, grant, pdf, upload


def test_account_zip_and_deletion_cover_all_phase45_collections_and_private_objects(app):
    client, repo, objects = app
    grant(client, OTHER)
    other = upload(client, OTHER).json()["data"]["evidence_id"]
    eid = upload(client).json()["data"]["evidence_id"]
    removed = upload(client, data=pdf(b"removed")).json()["data"]["evidence_id"]
    assert client.delete(f"{PREFIX}/evidence/{removed}", headers=auth()).is_success
    rights = build_rights_store(repo)
    current_day = pakistan_today()
    assessment = EmploymentAssessment(
        assessment_id="assessment-one",
        user_id=UID,
        employment_id=None,
        period_start=current_day,
        period_end=current_day,
        jurisdiction=None,
    )
    inv = Investigation(
        investigation_id="investigation-one",
        user_id=UID,
        employment_id=None,
        issue="unpaid_wages",
        period_start=current_day,
        period_end=current_day,
        missing_evidence=["bank_record"],
    )
    report_path = f"{user_prefix('reports', UID)}contract-one"
    complaint_path = f"{user_prefix('reports', UID)}complaint-one"
    c = complaint(UID, evidence_ids=[eid])
    c.versions[0].pdf_path = complaint_path
    draft = contract(UID, pdf_path=report_path)
    client.portal.call(rights.put_assessment, assessment)
    client.portal.call(rights.put_investigation, inv)
    client.portal.call(rights.create_contract, draft)
    client.portal.call(rights.create_complaint, c)
    client.portal.call(objects.put, report_path, PDF, "application/pdf")
    client.portal.call(objects.put, complaint_path, PDF, "application/pdf")
    client.portal.call(
        rights.put_extraction,
        EvidenceExtraction(
            extraction_id="extraction-one",
            user_id=UID,
            evidence_id=eid,
            model_calls=0,
        ),
    )
    client.portal.call(
        rights.add_handoff,
        HandoffEvent(
            handoff_id="handoff-one",
            user_id=UID,
            complaint_id=c.complaint_id,
            complaint_version=1,
            authority_id="authority-one",
            action="portal_opened",
        ),
    )
    case = client.portal.call(CaseService(rights, objects).create_from_complaint, UID, c.complaint_id)
    route = f"{PREFIX}/account/export"
    response = client.get(route, headers=auth())
    export = response.json()["data"]["data"]
    assert all(export[collection] for collection in PHASE45_COLLECTIONS)
    assert all("storage_path" not in row for row in export["evidence"])
    assert "pdf_path" not in export["contracts"][0]["versions"][0]
    archive = client.get(route, params={"format": "zip"}, headers=auth())
    assert archive.status_code == 200, archive.text
    with ZipFile(BytesIO(archive.content)) as zipfile:
        assert set(zipfile.namelist()) == {
            "account.json",
            f"evidence/{eid}.pdf",
            f"contracts/{draft.contract_id}-v1.pdf",
            f"complaints/{c.complaint_id}-v1.pdf",
        }
        assert zipfile.read(f"evidence/{eid}.pdf") == PDF
    deletion = client.request(
        "DELETE",
        f"{PREFIX}/account",
        headers=auth(),
        json={
            "confirmation": "DELETE MY ACCOUNT",
        },
    )
    assert deletion.is_success, deletion.text
    assert "active database and private object storage" in deletion.json()["data"]["note"]
    erased = client.get(route, headers=auth()).json()["data"]["data"]
    assert not any(erased[collection] for collection in PHASE45_COLLECTIONS)
    assert client.portal.call(objects.get, report_path) is None
    assert client.portal.call(objects.get, complaint_path) is None
    assert client.get(f"{PREFIX}/cases/{case.case_id}", headers=auth()).status_code == 404
    assert client.get(f"{PREFIX}/evidence/{other}", headers=auth(OTHER)).status_code == 200


def test_archive_includes_contract_versions_before_and_after_linked_evidence_deletion(app):
    client, _, _ = app
    generated = client.post(
        f"{PREFIX}/contracts/generate",
        headers=auth(),
        json={"language": "en", "fields": CONTRACT_FIELDS},
    )
    assert generated.status_code == 201, generated.text
    identifier = generated.json()["data"]["contract_id"]
    path = f"{PREFIX}/contracts/{identifier}"
    linked = client.post(f"{path}/to-evidence", headers=auth())
    assert linked.status_code == 200, linked.text
    evidence_id = linked.json()["data"]["evidence_id"]
    edited = client.patch(path, headers=auth(), json={"base_version": 1, "fields": {"job_title": "Sample editor"}})
    assert edited.status_code == 200, edited.text
    expected = {
        f"contracts/{identifier}-v{version}.pdf": client.get(
            f"{path}/pdf", params={"version": version}, headers=auth()
        ).content
        for version in (1, 2)
    }
    for deleted in (False, True):
        if deleted:
            assert client.delete(f"{PREFIX}/evidence/{evidence_id}", headers=auth()).status_code == 200
        result = client.get(f"{PREFIX}/account/export", headers=auth(), params={"format": "zip"})
        assert result.status_code == 200, result.text
        with ZipFile(BytesIO(result.content)) as zipfile:
            assert (f"evidence/{evidence_id}.pdf" in zipfile.namelist()) is not deleted
            assert all(zipfile.read(name) == content for name, content in expected.items())
