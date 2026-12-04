import sys
from datetime import date
from types import ModuleType
from uuid import uuid4

import pytest

from haqmera.agents import rights_resolution
from haqmera.api import evidence as evidence_api
from haqmera.core.localization import Locale
from haqmera.legal.answer import answer_rights_question
from haqmera.legal.registry import load_registry
from haqmera.schemas.common import Language, Script, pakistan_today
from haqmera.schemas.rights import ClaimKind, Jurisdiction
from haqmera.storage.rights_store import build_rights_store
from tests_p45.documents.support import CONTRACT_FIELDS
from tests_p45.vault.fixtures import app as app
from tests_p45.vault.support import OTHER, PREFIX, UID, auth, grant, upload


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("What is the minimum wage in Lahore?", Jurisdiction.PUNJAB),
        ("What is the minimum wage in Karachi?", Jurisdiction.SINDH),
        ("What is the minimum wage in Mirpur Khas?", Jurisdiction.SINDH),
        ("What is the minimum wage in Sindh and Lahore?", None),
    ],
)
async def test_rights_uses_question_jurisdiction_without_mixing_profile_records(question, expected):
    result = await answer_rights_question(
        None,
        question,
        language=Locale(Language.ENGLISH),
        jurisdiction=Jurisdiction.BALOCHISTAN,
        user_context={"terms": {"rate_pkr": "800"}},
        registry=load_registry(),
        ctx=None,
    )
    assert result.jurisdiction == expected
    assert all(claim.kind != ClaimKind.USER_TERM for claim in result.claims)
    assert any(claim.kind == ClaimKind.VERIFIED_PROVISION for claim in result.claims) == (
        expected == Jurisdiction.PUNJAB
    )


@pytest.mark.parametrize(
    ("question", "language", "script"),
    [
        ("What was the minimum wage in Punjab in 2024?", "en", "native"),
        ("پنجاب میں ۲۰۲۴ کی کم از کم اجرت کتنی تھی؟", "ur", "native"),
        ("Punjab mein 2024 ki kam az kam ujrat kitni thi?", "ur", "roman"),
        ("پنجاب وچ ۲۰۲۴ دی گھٹ توں گھٹ مزدوری کنی سی؟", "pa", "native"),
        ("What was the minimum wage in Punjab on 2024-02-30?", "en", "native"),
        ("What was the minimum wage in Punjab on 14 August 2024?", "en", "native"),
        ("What was the minimum wage in Punjab on 14/08/2024?", "en", "native"),
        ("What will the minimum wage in Punjab be on 2099-01-01?", "en", "native"),
    ],
)
async def test_ambiguous_invalid_or_future_date_never_returns_current_rate(question, language, script):
    answer = await answer_rights_question(
        None,
        question,
        language=Locale(Language(language), Script(script)),
        jurisdiction=None,
        user_context={},
        registry=None,
        ctx=None,
    )
    assert answer.claims[0].kind == ClaimKind.MISSING_INFORMATION
    assert all(not claim.citations and "40,000" not in claim.text for claim in answer.claims)
    assert answer.model_calls == 0


async def test_before_notice_start_keeps_later_gazette_out(monkeypatch):
    monkeypatch.setattr("haqmera.legal.answer.pakistan_today", lambda: date(2026, 12, 2))
    result = await answer_rights_question(
        None,
        "What was the minimum wage in Punjab on 2025-06-30?",
        language=Locale(Language.ENGLISH),
        jurisdiction=None,
        user_context={"terms": {"rate_pkr": "700"}},
        registry=None,
        ctx=None,
    )
    assert all(citation.source_id != "pb-minimum-wage-2025" for claim in result.claims for citation in claim.citations)
    assert all(claim.kind != ClaimKind.USER_TERM and "40,000" not in claim.text for claim in result.claims)


@pytest.mark.parametrize("status", ["partial", "complete"])
async def test_rights_uses_only_complete_contractual_shortfalls(status):
    result = await answer_rights_question(
        None,
        "When are wages paid?",
        language=Locale(Language.ENGLISH),
        jurisdiction=None,
        user_context={
            "ledger_summary": {
                "basis": "contractual",
                "status": status,
                "outstanding_pkr": "450.25",
                "period_start": "2026-07-01",
                "period_end": "2026-07-31",
            }
        },
        registry=None,
        ctx=None,
    )
    assert any(claim.kind == ClaimKind.POTENTIAL_CONCERN for claim in result.claims) == (status == "complete")


@pytest.mark.parametrize(
    "question",
    [
        "What is the minimum wage in Karachi?",
        "What is the minimum wage in Sindh and Punjab?",
        "What was the minimum wage in Punjab in 2024?",
    ],
)
def test_rights_api_never_sends_mismatched_scope_to_punjab_library(app, monkeypatch, question):
    client, _, _ = app

    async def unexpected_search(*args, **kwargs):
        pytest.fail("A country subregion or date outside the fallback scope reached the Punjab library")

    monkeypatch.setattr(rights_resolution, "search_for_rights_agent", unexpected_search)
    session = client.post(f"{PREFIX}/sessions", headers=auth()).json()["data"]["session_id"]
    response = client.post(
        f"{PREFIX}/rights/ask", headers=auth(), json={"session_id": session, "text": question, "client_language": "en"}
    )
    assert response.status_code == 200, response.text
    assert "answer" in response.json()["data"]["results"][0]["data"]


@pytest.mark.parametrize("coercion", [False, True])
def test_protection_accepts_answer_to_its_debt_coercion_question(app, coercion):
    client, _, _ = app
    response = client.post(
        f"{PREFIX}/protection/assess",
        headers=auth(),
        json={
            "issues": ["unpaid_wages"],
            "jurisdiction": "punjab",
            "immediate_danger": False,
            "documents_withheld": False,
            "movement_restricted": False,
            "debt_to_employer": True,
            "debt_used_to_compel_work": coercion,
        },
    )
    assert response.status_code == 200, response.text
    result = response.json()["data"]
    assert result["urgent"] is coercion and result["model_calls"] == 0
    assert "ask_debt_coercion" not in result["questions"]
    assert ("reach_safety" in result["options"]) is coercion


@pytest.mark.parametrize(
    ("create", "get", "id_key", "fields"),
    [
        ("/rights/check", "/rights/check", "assessment_id", {"language": "en"}),
        (
            "/complaints/investigate",
            "/complaints/investigations",
            "investigation_id",
            {"issue": "unpaid_wages", "user_account": "Fixture worker narrative"},
        ),
    ],
)
def test_saved_snapshot_can_be_reopened_only_by_its_owner(app, create, get, id_key, fields):
    client, _, _ = app
    grant(client, OTHER)
    day = pakistan_today().isoformat()
    created = client.post(f"{PREFIX}{create}", headers=auth(), json={"start": day, "end": day, **fields})
    assert created.is_success, created.text
    snapshot = created.json()["data"]
    url = f"{PREFIX}{get}/{snapshot[id_key]}"
    reopened = client.get(url, headers=auth(), params={"language": "en"})
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["data"] == snapshot
    assert client.get(url, headers=auth(OTHER)).status_code == 404
    assert client.get(url).status_code == 401


def test_contract_publication_and_explanation_respect_selected_version(app):
    client, _, _ = app
    fields = {**CONTRACT_FIELDS, "payment_schedule": "Every Friday"}
    created = client.post(f"{PREFIX}/contracts/generate", headers=auth(), json={"fields": fields, "language": "en"})
    assert created.status_code == 201, created.text
    url = f"{PREFIX}/contracts/{created.json()['data']['contract_id']}"
    updated = client.patch(url, headers=auth(), json={"base_version": 1, "fields": {"rate_pkr": "2300.00"}})
    assert updated.status_code == 200, updated.text
    old = client.get(f"{url}/explanation?language=pa&version=1", headers=auth()).json()["data"]
    assert "ہر جمعہ نوں" in old["text"] and "Every Friday" not in old["text"] and "2,300" not in old["text"]
    assert client.post(f"{url}/to-evidence?version=1", headers=auth()).status_code == 409
    assert client.get(f"{PREFIX}/evidence", headers=auth()).json()["data"]["items"] == []
    attached = client.post(f"{url}/to-evidence?version=2", headers=auth())
    assert attached.status_code == 200, attached.text
    evidence_id = attached.json()["data"]["evidence_id"]
    assert client.delete(f"{PREFIX}/evidence/{evidence_id}", headers=auth()).is_success
    assert client.get(url, headers=auth()).json()["data"]["evidence_id"] is None


def test_complaint_rejects_blank_approval_and_explains_exact_earlier_version(app):
    client, _, _ = app
    day = pakistan_today().isoformat()
    investigation = client.post(
        f"{PREFIX}/complaints/investigate",
        headers=auth(),
        json={"start": day, "end": day, "issue": "unpaid_wages", "user_account": "Earlier worker statement"},
    )
    assert investigation.status_code == 201, investigation.text
    created = client.post(
        f"{PREFIX}/complaints/generate",
        headers={**auth(), "Idempotency-Key": "audit-blank-name"},
        json={
            "investigation_id": investigation.json()["data"]["investigation_id"],
            "overrides": {"worker_name": "  ", "employer_name": "Fixture Employer"},
        },
    )
    assert created.status_code == 201, created.text
    draft = created.json()["data"]
    url = f"{PREFIX}/complaints/{draft['complaint_id']}"
    rejected = client.post(
        f"{url}/approve",
        headers=auth(),
        json={"version": 1, "content_sha256": draft["versions"][0]["content_sha256"]},
    )
    assert rejected.status_code == 422
    assert client.get(f"{PREFIX}/cases", headers=auth()).json()["data"] == []
    edited = client.patch(
        url,
        headers=auth(),
        json={"base_lock": draft["version_lock"], "patch": {"description": "Later worker statement"}},
    )
    assert edited.status_code == 200, edited.text
    earlier = client.get(f"{url}/explanation?version=1&language=en", headers=auth()).json()["data"]
    assert earlier["text"].startswith("Earlier version 1\n")
    assert "Earlier worker statement" in earlier["text"] and "Later worker statement" not in earlier["text"]


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        (([], ["text_too_long"], 0), (413, "VALIDATION_ERROR")),
        (([], ["unsupported"], 0), (415, "VALIDATION_ERROR")),
        (([], ["unreadable"], 1), (502, "INVALID_MODEL_OUTPUT")),
    ],
)
def test_analysis_with_no_reviewable_fields_leaves_no_proposal(app, monkeypatch, result, expected):
    client, repo, _ = app
    eid = upload(client).json()["data"]["evidence_id"]
    extract = ModuleType("haqmera.automation.evidence_ai")

    async def analyse(*args, **kwargs):
        return result

    extract.extract_document = analyse
    monkeypatch.setitem(sys.modules, extract.__name__, extract)
    monkeypatch.setattr(client.app.state.services, "model_client", object())
    response = client.post(f"{PREFIX}/evidence/analyse", headers=auth(), json={"evidence_id": eid})
    assert (response.status_code, response.json()["error"]["code"]) == expected
    assert client.portal.call(build_rights_store(repo).get_evidence_item, UID, eid).extraction_ids == []


@pytest.mark.parametrize("infected", [False, True])
def test_analysis_preflight_checks_capacity_and_quarantine(app, monkeypatch, infected):
    client, repo, _ = app
    eid = upload(client).json()["data"]["evidence_id"]
    endpoint = f"{PREFIX}/evidence/{eid}"
    url = client.get(f"{endpoint}/url", headers=auth()).json()["data"]["url"]
    item = client.portal.call(repo.get_doc, UID, "evidence", eid)
    item.update(scan_status="infected" if infected else "not_scanned", extraction_ids=[uuid4().hex for _ in range(20)])
    client.portal.call(repo.put_doc, UID, "evidence", eid, item)

    def unexpected_extractor(*args, **kwargs):
        pytest.fail("Provider dispatch attempted for unusable evidence")

    monkeypatch.setattr(evidence_api, "integration", unexpected_extractor)
    result = client.post(f"{PREFIX}/evidence/analyse", headers=auth(), json={"evidence_id": eid})
    assert result.status_code == (404 if infected else 409), result.text
    assert client.get(endpoint, headers=auth()).status_code == 200
    assert client.get(f"{endpoint}/url", headers=auth()).status_code == (404 if infected else 200)
    assert client.get(url, headers=auth()).status_code == (404 if infected else 200)


def test_last_month_wage_question_is_answered_without_asking_for_a_date() -> None:
    """Production E2E 2026-12-02: 'last month' made English rights answers demand a YYYY-MM-DD date."""
    from haqmera.legal.answer import question_date

    assert question_date("My employer did not pay my full salary last month. What are my rights?") == (False, None)
    assert question_date("What was the minimum wage last year?")[0] is True
