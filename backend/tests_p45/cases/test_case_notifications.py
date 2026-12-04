from datetime import datetime, timedelta
from functools import partial

import pytest

from haqmera.automation.case_reminders import CASE_REMINDER_COPY, KARACHI, REMINDER_TIME
from haqmera.automation.reminders import run_due_reminders
from haqmera.cases.service import CaseService
from haqmera.schemas.common import pakistan_today, utcnow
from haqmera.schemas.rights import ComplaintStatus, Investigation
from haqmera.storage.diary import DiaryRepository
from haqmera.storage.rights_store import build_rights_store
from tests_p45.vault.fixtures import app as app
from tests_p45.vault.support import PREFIX, UID, auth, complaint, grant

BASE = f"{PREFIX}/cases"


def create_case(app):
    client, repo, objects = app
    store = build_rights_store(repo)
    c = complaint(UID)
    client.portal.call(store.create_complaint, c)
    return client.portal.call(CaseService(store, objects).create_from_complaint, UID, c.complaint_id)


def run(client, repo, now):
    return client.portal.call(partial(run_due_reminders, DiaryRepository(repo), repo, now, limit=50))


def test_case_and_document_reminders_dispatch_once_even_with_scheduler_retries(app):
    client, repo, _ = app
    case = create_case(app)
    today = pakistan_today()
    path = f"{BASE}/{case.case_id}"
    assert (
        client.post(
            f"{path}/follow-up",
            headers={**auth(), "Idempotency-Key": "follow-up-1"},
            json={
                "note": "I was asked for papers",
                "follow_up_date": today.isoformat(),
                "documents_requested": True,
            },
        ).status_code
        == 200
    )
    now = datetime.combine(today, REMINDER_TIME, KARACHI) + timedelta(hours=12)
    assert run(client, repo, now)["notified"] == 2
    assert run(client, repo, now + timedelta(days=2))["notified"] == 0
    notifications = client.get(f"{PREFIX}/notifications", headers=auth()).json()["data"]
    assert {item["message_key"] for item in notifications} == {"case_follow_up", "documents_requested"}
    assert len({item["delivery_key"] for item in notifications}) == 2


@pytest.mark.parametrize(
    ("language", "script", "index"), [("ur", "native", 0), ("ur", "roman", 1), ("pa", "native", 2), ("en", "native", 3)]
)
def test_reminder_copy_uses_worker_locale_at_read_time(app, language, script, index):
    client, repo, _ = app
    store = build_rights_store(repo)
    c = complaint(UID, status=ComplaintStatus.AWAITING_REVIEW)
    client.portal.call(store.create_complaint, c)
    response = client.patch(
        f"{PREFIX}/preferences",
        headers=auth(),
        json={
            "language": language,
            "script": script,
        },
    )
    assert response.status_code == 200
    assert run(client, repo, utcnow() + timedelta(minutes=1))["notified"] == 1
    item = client.get(f"{PREFIX}/notifications", headers=auth()).json()["data"][0]
    assert (item["title"], item["body"]) == tuple(copy[index] for copy in CASE_REMINDER_COPY["approval_pending"])


@pytest.mark.parametrize("mode", ["quiet", "withdrawn-consent", "resolved", "rescheduled"])
def test_reminder_checks_preference_consent_and_current_case_state(app, mode):
    client, repo, _ = app
    case = create_case(app)
    today = pakistan_today()
    path = f"{BASE}/{case.case_id}"
    response = client.post(
        f"{path}/follow-up",
        headers={**auth(), "Idempotency-Key": "follow-up-1"},
        json={
            "note": "Check next steps",
            "follow_up_date": today.isoformat(),
        },
    )
    assert response.status_code == 200
    now = datetime.combine(today, REMINDER_TIME, KARACHI) + timedelta(minutes=1)
    now = max(now, utcnow() + timedelta(minutes=1))
    if mode == "quiet":
        assert client.patch(f"{PREFIX}/preferences", headers=auth(), json={"quiet_mode": True}).is_success
    elif mode == "withdrawn-consent":
        grant(client, enabled=False)
    elif mode == "resolved":
        assert client.post(f"{path}/status", headers=auth(), json={"status": "resolved"}).is_success
    else:
        assert client.post(
            f"{path}/follow-up",
            headers={**auth(), "Idempotency-Key": "follow-up-2"},
            json={
                "note": "New time",
                "follow_up_date": (today + timedelta(days=2)).isoformat(),
            },
        ).is_success
    assert run(client, repo, now)["notified"] == 0
    if mode == "quiet":
        assert client.patch(f"{PREFIX}/preferences", headers=auth(), json={"quiet_mode": False}).is_success
    elif mode == "withdrawn-consent":
        grant(client, enabled=True)
    expected = 0 if mode == "resolved" else 1
    assert run(client, repo, now + timedelta(days=3))["notified"] == expected


def test_draft_idle_and_investigation_missing_evidence_reminders(app):
    client, repo, _ = app
    store = build_rights_store(repo)
    for age in (1, 5):
        client.portal.call(store.create_complaint, complaint(UID, status=ComplaintStatus.DRAFT, age=age))
    today = pakistan_today()
    inv = Investigation(
        investigation_id="investigation-one",
        user_id=UID,
        employment_id=None,
        issue="unpaid_wages",
        period_start=today,
        period_end=today,
        missing_evidence=["bank_record"],
    )
    client.portal.call(store.put_investigation, inv)
    assert run(client, repo, utcnow() + timedelta(minutes=1))["notified"] == 2
    notices = client.get(f"{PREFIX}/notifications", headers=auth()).json()["data"]
    assert {item["message_key"] for item in notices} == {"complaint_incomplete", "evidence_missing"}


def test_awaiting_review_complaint_gets_one_idle_reminder_after_initial_prompt(app):
    client, repo, _ = app
    store = build_rights_store(repo)
    c = complaint(UID, status=ComplaintStatus.AWAITING_REVIEW)
    client.portal.call(store.create_complaint, c)
    first_run = utcnow() + timedelta(minutes=1)
    assert run(client, repo, first_run)["notified"] == 1
    assert run(client, repo, first_run + timedelta(days=4))["notified"] == 1
    assert run(client, repo, first_run + timedelta(days=5))["notified"] == 0
    notices = client.get(f"{PREFIX}/notifications", headers=auth()).json()["data"]
    assert {item["message_key"] for item in notices} == {"approval_pending", "complaint_incomplete"}
