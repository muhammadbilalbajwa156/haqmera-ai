"""Production registry coverage against the owner-supplied Punjab documents."""

import json
import re
import shutil
import subprocess
from collections import defaultdict
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from haqmera.config import Settings
from haqmera.legal.answer import answer_rights_question
from haqmera.legal.registry import load_registry
from haqmera.main import create_app
from haqmera.rights_copy import matches_reply_script
from haqmera.schemas.common import Language
from haqmera.schemas.rights import Jurisdiction, LegalTopic, VerificationStatus
from haqmera.storage.local import LocalDevRepository
from tests_p3.api.support import DEV_KEY, PREFIX, auth

from .test_api import _add_job

_DATA = Path(__file__).resolve().parents[2] / "haqmera/legal/data"
_OFFICIAL = _DATA / "official"
_SOURCES_DOC = Path(__file__).resolve().parents[3] / "docs/LEGAL_SOURCES.md"
_REVIEW_DATE = date(2026, 12, 1)
_EFFECTIVE = date(2025, 7, 1)
_PRIOR_END = date(2025, 6, 30)
_PUNJAB = Jurisdiction.PUNJAB
_NOTICE = "pb-minimum-wage-2025"
_CODE = "pb-labour-code-2026"
_PAYMENT = "pb-payment-wages"
_WAGES_ACT = "pb-minimum-wages-act"
_RATES = ("40,000", "1,538.46", "192.31")
_PDFS = {
    _PAYMENT: "payment-of-wages-act-1936-punjab.pdf",
    _WAGES_ACT: "punjab-minimum-wages-act-2019.pdf",
    _CODE: "punjab-labour-code-2026.pdf",
    _NOTICE: "punjab-minimum-wage-notification-2025.pdf",
}


@pytest.fixture(scope="module")
def raw():
    return json.loads((_DATA / "registry.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("source_id", "publication", "effective", "status"),
    (
        (_PAYMENT, date(1936, 5, 2), date(1937, 3, 28), VerificationStatus.VERIFIED),
        (_WAGES_ACT, date(2019, 12, 13), date(2019, 12, 13), VerificationStatus.VERIFIED),
        (_CODE, date(2026, 2, 10), None, VerificationStatus.UNVERIFIED),
        (_NOTICE, date(2025, 9, 9), _EFFECTIVE, VerificationStatus.VERIFIED),
    ),
)
def test_pdf_bytes_and_printed_dates(source_id, publication, effective, status):
    source = load_registry().get_source(source_id)
    assert source.jurisdiction == _PUNJAB
    assert source.publication_date == publication
    assert source.effective_date == effective and source.effective_to is None
    assert source.verification_status == status
    assert source.last_verified == _REVIEW_DATE
    assert source.official_url.scheme == "https"
    assert "Official document supplied by the project owner" in source.verification_note
    assert source.content_sha256 == sha256((_OFFICIAL / _PDFS[source_id]).read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def pdf_text():
    pdftotext = shutil.which("pdftotext")
    if pdftotext is None:
        pytest.skip("Poppler pdftotext is required to compare the PDF text layer")

    return {
        source_id: subprocess.run(  # noqa: S603 — resolved executable and fixed checked-in data paths
            [pdftotext, "-layout", str(_OFFICIAL / _PDFS[source_id]), "-"],
            check=True,
            capture_output=True,
            encoding="utf-8",
        ).stdout
        for source_id in (_PAYMENT, _WAGES_ACT, _CODE)
    }


@pytest.mark.parametrize("source_id", (_PAYMENT, _WAGES_ACT, _CODE))
def test_pdf_excerpts_match_the_printed_section_when_poppler_is_available(raw, pdf_text, source_id):
    pdf = pdf_text[source_id]
    markers = list(re.finditer(r"^\s*(\d+\.)\s+[A-Z][^\n]+", pdf, re.MULTILINE))
    sections = defaultdict(list)
    for index, marker in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(pdf)
        sections[marker[1]].append(" ".join(pdf[marker.start() : end].split()))
    provisions = [row for row in raw["provisions"] if row["source_id"] == source_id]
    assert provisions
    for row in provisions:
        excerpt = " ".join(row["text"].split())
        assert any(excerpt in text for text in sections[row["section_ref"]]), row["provision_id"]


def test_repeal_inventory_matches_all_26_printed_titles(pdf_text):
    repeals = re.search(
        r"^435\. Repeal and savings\.- \(1\).*?\(2\)\s+Notwithstanding such repeal", pdf_text[_CODE], re.M | re.S
    )
    assert repeals is not None
    text = re.sub(r"^.*The Punjab Labour Code 2026 \(IX of 2026\)\s+171$", "", repeals[0], flags=re.M)
    printed = re.findall(r"^\s*\(([a-z])\)\s+(.*?)(?:;|\.(?=\s*\(2\)))", text, re.M | re.S)
    documented = re.findall(r"^\| \(([a-z])\) \| (.*) \|$", _SOURCES_DOC.read_text(encoding="utf-8"), re.M)
    assert len(printed) == 26
    assert documented == [(letter, " ".join(title.split())) for letter, title in printed]


def test_all_new_excerpts_have_topics_and_four_reviewed_summaries(raw):
    registry = load_registry()
    for row in raw["provisions"]:
        if row["source_id"] in _PDFS:
            assert row["topics"]
            assert matches_reply_script("en", row["summary_en"])
            for locale in ("ur", "ur-roman", "pa"):
                assert matches_reply_script(locale, registry.localized_summary(row["provision_id"], locale))


@pytest.mark.parametrize(
    ("provision_id", "section_ref", "topic", "anchors"),
    (
        ("pb-labour-code-1", "1.", "employment_conditions", ("Government specifies", "official Gazette")),
        ("pb-labour-code-165-period", "165.", "wage_payment", ("one month", "bank account")),
        ("pb-labour-code-165-due", "165.", "wage_payment", ("second day", "seventh day", "two working days")),
        ("pb-labour-code-167", "167.", "minimum_wage", ("notified minimum", "authorised deductions")),
        ("pb-labour-code-168", "168.", "deductions", ("statutory contributions", "qualifying services")),
        ("pb-labour-code-172", "172.", "deductions", ("accept", "value supplied")),
        ("pb-labour-code-176", "176.", "working_hours", ("eight hours", "48", "50", "56")),
        ("pb-labour-code-179", "179.", "overtime", ("two hours", "eight a week", "double", "triple")),
        ("pb-labour-code-180", "180.", "working_hours", ("one-hour break", "six hours")),
        ("pb-labour-code-181", "181.", "working_hours", ("12 consecutive hours",)),
        ("pb-labour-code-182", "182.", "leave", ("24 consecutive hours", "Sunday")),
        ("pb-labour-code-183", "183.", "leave", ("paid leave", "public holidays")),
        ("pb-labour-code-192", "192.", "leave", ("18 calendar days", "12 months")),
        ("pb-labour-code-193", "193.", "leave", ("eight paid sick days", "16 days")),
        ("pb-labour-code-194", "194.", "leave", ("14 paid quarantine days", "social security")),
        ("pb-labour-code-195", "195.", "leave", ("ten paid casual days", "three")),
        ("pb-labour-code-196", "196.", "leave", ("130 days", "social security")),
        ("pb-labour-code-197", "197.", "leave", ("six weeks", "eight weeks", "eligibility")),
        ("pb-labour-code-198", "198.", "leave", ("seven calendar days", "two or more surviving children")),
        ("pb-labour-code-222", "222.", "domestic_work", ("under 18", "part-time light work")),
        ("pb-labour-code-223", "223.", "domestic_work", ("eight hours", "12 consecutive", "48", "double")),
        ("pb-labour-code-224", "224.", "domestic_work", ("written agreement", "24 hours")),
        ("pb-labour-code-293", "293.", "complaint_procedure", ("Payment of Wages Authority", "delayed pay")),
        ("pb-labour-code-318", "318.", "minimum_wage", ("Minimum Wages Board", "Gazette publication")),
        ("pb-labour-code-335", "335.", "complaint_procedure", ("three months", "Labour Court")),
        ("pb-labour-code-338", "338.", "complaint_procedure", ("Authority", "three years", "Sufficient cause")),
        ("pb-labour-code-344", "344.", "complaint_procedure", ("Dispute Resolution Committee", "90 days")),
        ("pb-labour-code-435", "435.", "employment_conditions", ("26 laws", "Pending cases", "Older statutory")),
        ("pb-payment-wages-4", "4.", "wage_payment", ("one month",)),
        ("pb-payment-wages-5", "5.", "wage_payment", ("1,000", "seventh day", "tenth day", "second working day")),
        ("pb-payment-wages-7", "7.", "deductions", ("type allowed",)),
        ("pb-payment-wages-11", "11.", "deductions", ("accepted", "value supplied")),
        ("pb-payment-wages-15", "15.", "complaint_procedure", ("authority", "three years", "sufficient cause")),
        ("pb-minimum-wages-act-6", "6.", "minimum_wage", ("Gazette", "effective date", "exceptions")),
        ("pb-minimum-wages-act-11", "11.", "minimum_wage", ("declared rate", "higher rate")),
        ("pb-minimum-wages-act-12", "12.", "complaint_procedure", ("authority", "six months", "one year")),
        ("pb-minimum-wage-2025-higher-rates", "3.", "employment_conditions", ("above the minimum",)),
        ("pb-minimum-wage-2025-equal-value", "4.", "employment_conditions", ("same wage rate", "equal value")),
    ),
)
def test_cited_findings_are_recorded(raw, provision_id, section_ref, topic, anchors):
    row = next(row for row in raw["provisions"] if row["provision_id"] == provision_id)
    assert row["section_ref"] == section_ref and topic in row["topics"]
    assert all(anchor in row["summary_en"] for anchor in anchors)


def test_code_is_excluded_and_wage_acts_are_retrievable_pending_commencement():
    registry = load_registry()
    for topic in LegalTopic:
        rows = registry.search("", jurisdictions=[_PUNJAB], topics=[topic], on_date=_REVIEW_DATE, limit=100)
        assert all(row.citation.source_id != _CODE for row in rows)
    for yardstick, query in ((_PAYMENT, "wage payment"), (_WAGES_ACT, "minimum wage")):
        rows = registry.search(query, jurisdictions=[_PUNJAB], on_date=_REVIEW_DATE)
        assert any(row.citation.source_id == yardstick for row in rows)
    assert not registry.search("wage payment", jurisdictions=[_PUNJAB], on_date=date(2014, 3, 18))
    assert registry.search("wage payment", jurisdictions=[_PUNJAB], on_date=date(2014, 3, 19))
    assert not registry.employment_rules(_PUNJAB, "factory", _REVIEW_DATE)


def test_2024_notice_has_only_verified_end_and_no_fabricated_amount():
    registry = load_registry()
    source = registry.get_source("pb-minimum-wage-2024")
    assert source.verification_status == VerificationStatus.SUPERSEDED
    assert source.publication_date == date(2024, 9, 6) and source.effective_to == _PRIOR_END
    assert source.effective_date is None and source.content_sha256 is None
    assert registry.minimum_wage(_PUNJAB, _PRIOR_END) is None


def test_gazette_rates_and_conditions(raw):
    registry = load_registry()
    schedule, rate = registry.wage_schedule(_PUNJAB, _EFFECTIVE)
    assert (rate.monthly_pkr, rate.daily_pkr, rate.hourly_pkr) == (
        Decimal(40000),
        Decimal("1538.46"),
        Decimal("192.31"),
    )
    assert (schedule.monthly_days, schedule.daily_hours) == (26, Decimal(8))
    assert set(schedule.workplaces) == {"commercial", "factory", "industrial", "shop"}
    assert schedule.requires_worker_category
    assert rate.applies_to == "Adult and adolescent workers in industrial and commercial establishments in Punjab"
    assert rate.citation.source_id == _NOTICE and rate.citation.section_ref == "(a)"
    notice = [row for row in raw["provisions"] if row["source_id"] == _NOTICE]
    transcript = (_OFFICIAL / "punjab-minimum-wage-notification-2025.transcript.txt").read_text()
    for row in notice:
        assert " ".join(row["text"].split()) in " ".join(transcript.split()), row["provision_id"]


def test_notice_deductions_retrieve_the_verified_agreement_and_amounts():
    rows = load_registry().search(
        "deduction for food transport and accommodation", jurisdictions=[_PUNJAB], on_date=_REVIEW_DATE
    )
    deduction = next(row for row in rows if row.citation.source_id == _NOTICE)
    assert deduction.citation.section_ref == "2."
    assert deduction.citation.verification_status == VerificationStatus.VERIFIED
    assert "subject to agreement between the employer and worker" in deduction.provision.text
    assert "Rs. 100/- per meal" in deduction.provision.text
    assert "Rs. 1,800/- per month" in deduction.provision.text
    assert "Rs. 2,000/- per month" in deduction.provision.text


async def test_amount_question_keeps_rate_when_model_suggests_a_statute():
    class SelectStatute:
        async def generate_structured(self, **kwargs):
            return SimpleNamespace(value=kwargs["response_model"](provision_ids=["pb-minimum-wages-act-6"]))

    answer = await answer_rights_question(
        SelectStatute(),
        "What is the minimum wage in Punjab?",
        language=Language.ENGLISH,
        jurisdiction=None,
        user_context=None,
        registry=load_registry(),
        ctx=None,
    )
    wage, *_ = answer.claims
    assert answer.model_calls == 1
    assert wage.citations[0].source_id == _NOTICE and all(rate in wage.text for rate in _RATES)


@pytest.fixture
def client():
    settings = Settings(
        environment="test",
        ai_provider="disabled",
        dev_auth_secret=DEV_KEY,
        otel_exporter="none",
        rate_limit_per_minute=100,
    )
    with TestClient(create_app(settings, repo=LocalDevRepository())) as client:
        yield client


@pytest.mark.parametrize(
    ("province", "day", "available"),
    (
        ("punjab", _EFFECTIVE, True),
        ("punjab", _REVIEW_DATE, True),
        ("punjab", _PRIOR_END, False),
        ("sindh", _REVIEW_DATE, False),
    ),
)
def test_minimum_wage_endpoint_scope_and_start(client, province, day, available):
    response = client.get(
        f"{PREFIX}/rights/minimum-wage", headers=auth(), params={"jurisdiction": province, "on_date": day.isoformat()}
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    if available:
        assert data["citation"]["source_id"] == _NOTICE and data["citation"]["official_url"]
        assert data["citation"]["verification_status"] == "verified"
        assert data["effective_from"] == "2025-07-01"
        assert tuple(map(Decimal, (data["monthly_pkr"], data["daily_pkr"], data["hourly_pkr"]))) == (
            Decimal("40000"),
            Decimal("1538.46"),
            Decimal("192.31"),
        )
    else:
        assert data is None


@pytest.mark.parametrize(
    ("lang", "script", "text", "key"),
    (
        ("en", "native", "What is the minimum wage in Punjab?", "en"),
        ("ur", "native", "پنجاب میں کم از کم اجرت کیا ہے؟", "ur"),
        ("ur", "roman", "Punjab mein kam az kam ujrat kya hai?", "ur-roman"),
        ("pa", "native", "پنجاب وچ گھٹ توں گھٹ مزدوری کنی اے؟", "pa"),
    ),
)
def test_ask_returns_a_localized_cited_wage_from_voice_transcript(client, lang, script, text, key):
    session = client.post(f"{PREFIX}/sessions", headers=auth()).json()["data"]["session_id"]
    response = client.post(
        f"{PREFIX}/rights/ask",
        headers=auth(),
        json={
            "session_id": session,
            "text": text,
            "client_language": lang,
            "client_script": script,
            "source": "voice_transcript",
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["execution"]["model_calls"] == 0
    answer = data["results"][0]["data"]["answer"]
    assert answer["jurisdiction"] == "punjab"
    claim = answer["claims"][0]
    assert claim["kind"] == "verified_provision" and claim["citations"][0]["source_id"] == _NOTICE
    summary = claim["text"].splitlines()[0]
    assert matches_reply_script(key, summary)
    assert all(rate in summary for rate in _RATES)


@pytest.mark.parametrize(
    ("lang", "script", "question", "key"),
    (
        ("en", "native", "When should wages be paid in Punjab?", "en"),
        ("ur", "native", "پنجاب میں اجرت کب ملنی چاہیے؟", "ur"),
        ("ur", "roman", "Punjab mein tankhwah kab milni chahiye?", "ur-roman"),
        ("pa", "native", "پنجاب وچ مزدوری کدوں ملنی چاہیدی اے؟", "pa"),
    ),
)
def test_ask_uses_the_verified_law_for_payment_timing(client, lang, script, question, key):
    session = client.post(f"{PREFIX}/sessions", headers=auth()).json()["data"]["session_id"]
    response = client.post(
        f"{PREFIX}/rights/ask",
        headers=auth(),
        json={"session_id": session, "text": question, "client_language": lang, "client_script": script},
    )
    assert response.status_code == 200, response.text
    answer = response.json()["data"]["results"][0]["data"]["answer"]
    claims = [claim for claim in answer["claims"] if claim["citations"]]
    assert claims
    assert all(citation["source_id"] == _PAYMENT for claim in claims for citation in claim["citations"])
    timing = next(claim for claim in claims if claim["citations"][0]["section_ref"] == "5.")
    assert matches_reply_script(key, timing["text"].splitlines()[0])


def test_assessment_exposes_the_verified_benchmark_without_assuming_age(client):
    job = _add_job(client)
    day = "2026-08-03"
    response = client.post(
        f"{PREFIX}/employment/{job}/terms",
        headers={**auth(), "Idempotency-Key": "verified-reference-terms"},
        json={
            "employment_id": job,
            "effective_from": day,
            "arrangement": "daily",
            "rate_pkr": "1000",
            "standard_hours_per_day": "8",
        },
    )
    assert response.status_code == 201, response.text
    response = client.get(
        f"{PREFIX}/rights/check", headers=auth(), params={"start": day, "end": day, "employment_id": job}
    )
    assert response.status_code == 200, response.text
    result = response.json()["data"]
    fact = result["sourced_facts"]["published_minimum_wage_daily_pkr"]
    assert fact == {
        "value": "1538.46",
        "provenance": "legally_sourced",
        "source_revision": load_registry().get_source(_NOTICE).content_sha256,
    }
    assert Decimal(result["facts"]["published_minimum_wage_monthly_pkr"]) == Decimal("40000")
    assert Decimal(result["facts"]["published_minimum_wage_hourly_pkr"]) == Decimal("192.31")
    assert "minimum_wage_coverage" in result["missing"]
    assert "verified_minimum_wage" not in result["missing"]
    assert any(c["source_id"] == _NOTICE for c in result["citations"])
    assert not any(c["message_key"] == "potential_minimum_wage_gap" for c in result["concerns"])
