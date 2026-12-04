import sys
from datetime import timedelta
from decimal import Decimal
from types import ModuleType

import pytest
from fastapi.testclient import TestClient

from haqmera.api import rights
from haqmera.config import Settings
from haqmera.main import create_app
from haqmera.schemas.rights import EmploymentAssessment
from haqmera.storage.local import LocalDevRepository
from tests_p3.api.support import DEV_KEY, OTHER, PREFIX, UID, auth, grant

from .conftest import TODAY

DAY = "2026-08-03"
AUTHENTICATED_ROUTES = [
    ("GET", "/rights"),
    ("GET", "/rights/sources"),
    ("GET", "/rights/minimum-wage?jurisdiction=punjab"),
    ("GET", "/protection/resources"),
    ("GET", "/rights/check"),
    ("POST", "/rights/check"),
    ("POST", "/protection/assess"),
]


class AssessmentStore:
    def __init__(self):
        self.assessments: dict[tuple[str, str], EmploymentAssessment] = {}

    async def put_assessment(self, assessment):
        self.assessments[assessment.user_id, assessment.assessment_id] = assessment


@pytest.fixture
def api(monkeypatch, registry):
    monkeypatch.setattr(rights, "load_registry", lambda: registry)
    store = AssessmentStore()
    module = ModuleType("haqmera.storage.rights_store")
    module.build_rights_store = lambda repo: store
    monkeypatch.setitem(sys.modules, module.__name__, module)
    repo = LocalDevRepository()
    settings = Settings(
        environment="test",
        ai_provider="disabled",
        dev_auth_secret=DEV_KEY,
        otel_exporter="none",
        rate_limit_per_minute=20,
    )
    app = create_app(settings, repo=repo)
    if f"{PREFIX}/rights/check" not in app.openapi()["paths"]:
        app.include_router(rights.router, prefix=PREFIX)
        app.openapi_schema = None
    with TestClient(app) as client:
        yield client, store


def _check(client, *, uid=UID, **overrides):
    return client.post(f"{PREFIX}/rights/check", headers=auth(uid), json={"start": DAY, "end": DAY} | overrides)


def _add_job(client):
    grant(client)
    response = client.patch(
        f"{PREFIX}/profile/consents",
        headers=auth(),
        json={"consents": {"store_employment_details": True}},
    )
    assert response.status_code == 200, response.text
    response = client.post(
        f"{PREFIX}/employment",
        headers=auth(),
        json={"occupation": "factory worker", "province": "punjab", "employment_type": "daily_wage"},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]["employment_id"]


def _add_diary(client, key, **body):
    response = client.post(f"{PREFIX}/diary/records", headers={**auth(), "Idempotency-Key": key}, json=body)
    assert response.status_code == 201, response.text
    return response.json()["data"]["record_id"]


@pytest.mark.parametrize(("method", "path"), AUTHENTICATED_ROUTES)
def test_all_endpoints_require_verified_authentication(method, path, api):
    client, _ = api
    response = client.request(method, f"{PREFIX}{path}", json={} if method == "POST" else None)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


@pytest.mark.parametrize(
    "path",
    [
        "/rights?limit=0",
        "/rights?topic=unknown",
        "/rights?offset=-1",
        "/rights/sources?limit=101",
        "/rights/minimum-wage",
        "/rights/minimum-wage?jurisdiction=unknown",
        f"/rights/minimum-wage?jurisdiction=punjab&on_date={TODAY + timedelta(days=30)}",
        "/protection/resources?jurisdiction=unknown",
    ],
)
def test_get_query_validation(path, api):
    client, _ = api
    response = client.get(f"{PREFIX}{path}", headers=auth())
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize(
    "body",
    [
        {"start": "2026-08-04"},
        {"start": "2024-08-04"},
        {"end": "2100-01-01"},
        {"employment_id": "../../employment"},
        {"user_id": OTHER},
    ],
)
def test_rights_check_rejects_bad_period_ids_or_submitted_owner(body, api):
    client, store = api
    grant(client)
    response = _check(client, **body)
    assert response.status_code == 422
    assert not store.assessments


@pytest.mark.parametrize("body", [{"issues": []}, {"issues": ["unsupported"]}, {"issues": ["other"], "user_id": OTHER}])
def test_protection_validation(body, api):
    client, _ = api
    response = client.post(f"{PREFIX}/protection/assess", headers=auth(), json=body)
    assert response.status_code == 422


def test_rights_check_requires_consent(api):
    client, store = api
    response = _check(client)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CONSENT_REQUIRED"
    assert not store.assessments


def test_protection_defaults_to_preferred_locale_without_storing_results(api):
    client, store = api
    response = client.post(
        f"{PREFIX}/protection/assess",
        headers=auth(),
        json={"issues": ["forced_labour"], "language": "ur", "script": "roman"},
    )
    body = response.json()["data"]
    assert response.status_code == 200
    assert body["urgent"] and body["model_calls"] == 0
    assert body["locale"] == "ur-roman"
    assert body["option_text"]["reach_safety"].startswith("Agar")
    assert not store.assessments


@pytest.mark.parametrize("language,script", [("ur", "native"), ("ur", "roman"), ("pa", "native"), ("en", "native")])
def test_protection_debt_follow_up_accepts_a_report_of_coercion(api, language, script):
    client, _ = api
    url = f"{PREFIX}/protection/assess"
    body = {
        "issues": ["unpaid_wages"],
        "debt_to_employer": True,
        "immediate_danger": False,
        "movement_restricted": False,
        "documents_withheld": False,
        "jurisdiction": "punjab",
        "language": language,
        "script": script,
    }
    ordinary = client.post(url, headers=auth(), json=body).json()["data"]
    assert not ordinary["urgent"] and ordinary["model_calls"] == 0
    assert ordinary["questions"] == ["ask_debt_coercion"]
    assert ordinary["question_text"]["ask_debt_coercion"]

    response = client.post(url, headers=auth(), json={**body, "issues": ["unpaid_wages", "forced_labour"]})
    assert response.status_code == 200
    reported = response.json()["data"]
    assert reported["urgent"] and reported["model_calls"] == 0
    assert reported["options"][:2] == ["reach_safety", "seek_emergency_help"]
    assert "ask_debt_coercion" not in reported["questions"]


def test_rights_check_uses_scoped_phase3_ledger_and_persists_snapshot(api):
    client, store = api
    job = _add_job(client)
    terms = client.post(
        f"{PREFIX}/employment/{job}/terms",
        headers={**auth(), "Idempotency-Key": "terms-test"},
        json={
            "employment_id": job,
            "effective_from": DAY,
            "arrangement": "daily",
            "rate_pkr": "750",
            "standard_hours_per_day": "8",
        },
    )
    assert terms.status_code == 201, terms.text
    record_id = _add_diary(client, "time-test", kind="work_day", work_date=DAY, hours_worked="10", employment_id=job)
    response = _check(client, employment_id=job, language="en")
    assert response.status_code == 200, response.text
    body = response.json()["data"]
    assert body["user_id"] == UID and body["employment_id"] == job
    assert body["model_calls"] == 0 and response.headers["Cache-Control"] == "no-store"
    concerns = {row["message_key"]: row for row in body["concerns"]}
    assert Decimal(concerns["potential_minimum_wage_gap"]["amount_pkr"]) == Decimal(50)
    assert record_id in concerns["potential_daily_hours"]["record_ids"]
    assert body["concern_text"][concerns["potential_daily_hours"]["concern_id"]].startswith("Your record")
    persisted = store.assessments[UID, body["assessment_id"]]
    assert persisted.concerns[0].citations
    assert len(store.assessments) == 1
    repeated = _check(client, employment_id=job, language="pa")
    assert repeated.json()["data"]["assessment_id"] == body["assessment_id"]
    assert len(store.assessments) == 1


def test_foreign_job_cannot_be_assessed(api):
    client, store = api
    job = _add_job(client)
    grant(client, uid=OTHER)
    response = _check(client, uid=OTHER, employment_id=job)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
    assert not store.assessments


def test_independent_paged_lookup_and_verified_rate(api):
    client, _ = api
    first = client.get(f"{PREFIX}/rights?jurisdiction=punjab&limit=1", headers=auth()).json()["data"]
    assert first["next_offset"] == 1
    second = client.get(
        f"{PREFIX}/rights?jurisdiction=punjab&limit=1&offset={first['next_offset']}", headers=auth()
    ).json()["data"]
    assert first["items"][0]["provision"]["provision_id"] != second["items"][0]["provision"]["provision_id"]
    rate = client.get(f"{PREFIX}/rights/minimum-wage?jurisdiction=punjab&on_date={DAY}", headers=auth())
    assert Decimal(rate.json()["data"]["daily_pkr"]) == Decimal(800)
    found = rate.json()["data"]["citation"]
    assert found["verification_status"] == "verified" and found["official_url"]
    missing = client.get(f"{PREFIX}/rights/minimum-wage?jurisdiction=sindh", headers=auth())
    assert missing.status_code == 200 and missing.json()["data"] is None


def test_routes_share_standard_admission_rate_limit(api):
    client, _ = api
    for _ in range(20):
        assert client.get(f"{PREFIX}/rights", headers=auth()).status_code == 200
    denied = client.get(f"{PREFIX}/protection/resources", headers=auth())
    assert denied.status_code == 429, denied.text
    assert denied.json()["error"]["code"] == "RATE_LIMITED"


def test_openapi_lists_all_owned_operations(api):
    client, _ = api
    paths = client.get("/openapi.json").json()["paths"]
    for method, route in AUTHENTICATED_ROUTES:
        endpoint = paths[f"{PREFIX}{route.split('?')[0]}"][method.lower()]
        assert endpoint["security"]
        assert {"200", "401", "429"}.issubset(endpoint["responses"])


def test_rights_preview_matches_post_without_saving_assessment(api):
    client, store = api
    job = _add_job(client)
    preview = client.get(
        f"{PREFIX}/rights/check", headers=auth(), params={"start": DAY, "end": DAY, "employment_id": job}
    )
    assert preview.status_code == 200, preview.text
    assert not store.assessments
    saved = _check(client, employment_id=job).json()["data"]
    assert preview.json()["data"]["assessment_id"] == saved["assessment_id"]
    assert (UID, saved["assessment_id"]) in store.assessments


def test_rights_check_includes_late_receipts_outside_display_window(api):
    client, store = api
    job = _add_job(client)
    response = client.post(
        f"{PREFIX}/employment/{job}/terms",
        headers={**auth(), "Idempotency-Key": "payday-terms"},
        json={
            "employment_id": job,
            "effective_from": DAY,
            "arrangement": "daily",
            "rate_pkr": "800",
            "standard_hours_per_day": "8",
            "payday_weekday": "monday",
        },
    )
    assert response.status_code == 201, response.text
    _add_diary(client, "worked", kind="work_day", work_date=DAY, hours_worked="8", employment_id=job)
    late = _add_diary(
        client,
        "late-receipt",
        kind="payment",
        payment_type="salary",
        amount_pkr="800",
        employment_id=job,
        payment_date="2026-08-10",
        covers_from=DAY,
        covers_to=DAY,
    )
    response = _check(client, employment_id=job)
    assert response.status_code == 200, response.text
    results = response.json()["data"]
    result = store.assessments[UID, results["assessment_id"]]
    concern = next(row for row in result.concerns if row.message_key == "potential_late_payment")
    assert concern.record_ids == [late]
    assert concern.params["paid"] == "2026-08-10"
