"""Regression coverage for the authenticated voice templates and the pre-router lookup."""

import asyncio
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fakes import FakeLLM

from haqmera.assistant.knowledge import knowledge_base, matching_entry, personal_answers, semantic
from haqmera.assistant.knowledge.entries_live import LAST_PAYMENT, MONTH_ATTENDANCE, MONTH_RECEIVED, TODAY_PAY
from haqmera.config import Settings
from haqmera.core.interfaces import Principal
from haqmera.core.localization import for_speech
from haqmera.core.orchestrator import build_core
from haqmera.core.routing import fast_route, route
from haqmera.runtime.context import RequestExecutionContext
from haqmera.runtime.state_changes import DefaultStateChangeApplier
from haqmera.schemas.common import Intent, Language
from haqmera.schemas.diary import DiaryRecord, EmploymentTerms, PayArrangement, PaymentType, RecordKind
from haqmera.schemas.domain import EmploymentInfo, WageEntry, WorkerProfile
from haqmera.schemas.envelope import AgentMessageRequest, IntentCandidate, RoutingDecision
from haqmera.security.consent import Consent
from haqmera.storage.diary import DiaryRepository
from haqmera.storage.local import LocalDevRepository
from haqmera.storage.records import DEFAULT_EMPLOYMENT_ID
from haqmera.voice_live.config import VoiceLiveSettings
from haqmera.voice_live.gate import MONEY, Facts, assess
from haqmera.voice_live.tools import LiveTools
from haqmera.voice_live.usage import Usage

TODAY = date(2026, 5, 5)
PRINCIPAL = Principal("worker", "dev")
SETTINGS = Settings(ai_provider="disabled")


@pytest.fixture
async def worker(monkeypatch):
    monkeypatch.setattr(personal_answers, "pakistan_today", lambda: TODAY)
    repo = LocalDevRepository()
    profile = WorkerProfile(
        user_id=PRINCIPAL.user_id,
        display_name="بلال خان",
        employment=EmploymentInfo(city="لاہور", occupation="مستری", agreed_rate_pkr=Decimal("1400")),
        consents={Consent.WAGE_RECORDS: True},
    )
    await repo.upsert_profile(profile, expected_version=None)
    core = build_core(SETTINGS, repo, None, DefaultStateChangeApplier(repo))
    return repo, profile, core


def context():
    return RequestExecutionContext("test-voice-answer", PRINCIPAL, SETTINGS)


def live_tools(worker, language):
    repo, _, core = worker

    async def emit(_event):
        pass

    return LiveTools(
        SimpleNamespace(repo=repo, settings=SETTINGS, orchestrator=core),
        VoiceLiveSettings(),
        PRINCIPAL,
        "test-session",
        language,
        Usage(),
        emit,
        operation_scope="test",
    )


async def live_question(worker, language, question):
    return await live_tools(worker, language).call("answer_app_question", {"question": question}, "test")


def payment_record(identifier, work, paid, amount):
    return DiaryRecord(
        user_id=PRINCIPAL.user_id,
        employment_id=DEFAULT_EMPLOYMENT_ID,
        record_id=identifier,
        idempotency_key=identifier,
        kind=RecordKind.PAYMENT,
        payment_type=PaymentType.WAGE,
        work_date=work,
        payment_date=paid,
        amount_pkr=Decimal(amount),
    )


async def test_live_template_amount_passes_the_output_gate(worker):
    repo, _, _ = worker
    work = date(2026, 4, 30)
    await DiaryRepository(repo).create_record(payment_record("may_payment", work, TODAY, "1200.50"))

    for language, question in (
        (Language.URDU, "آج مجھے کتنے پیسے ملے؟"),
        (Language.PUNJABI, "اج مینوں کنے پیسے ملے؟"),
        (Language.ENGLISH, "How much did I get paid today?"),
    ):
        result = await live_question(worker, language, question)
        assert result["status"] == "success"
        assert result["say"].startswith("بلال")
        assert "1200.50" in result["say"]
        facts = Facts()
        facts.add("answer_app_question", result)
        assert Decimal("1200.50") in facts.amounts
        assert assess(result["say"], facts).reason is None
        assert assess(result["say"].replace("1200.50", "5000"), facts).reason == MONEY
    earned = await live_question(worker, Language.URDU, "میری آج کی دیہاڑی کتنی ہے؟")
    assert earned["say"].startswith("آج کی دیہاڑی ابھی درج نہیں۔")


async def test_live_answers_use_and_echo_the_latest_question_in_the_same_session(worker):
    live = live_tools(worker, Language.PUNJABI)
    kb = knowledge_base()
    for turn, (question, expected) in enumerate(
        [
            ("What is my agreed wage?", "1400"),
            ("میرا نا کی ہے", "تہاڈا محفوظ ناں بلال خان اے۔"),
            ("حاضری کی ویلاوا", kb.by_id["wage.attendance"].say["pa"]),
            ("ریپورٹ کی میں بناواں", kb.by_id["report.monthly"].say["pa"]),
        ]
    ):
        result = await live.call("answer_app_question", {"question": question}, str(turn))
        assert result["status"] == "success"
        assert result["question"] == question
        assert for_speech(expected) in result["say"]


@pytest.mark.parametrize(
    ("question", "entry_id"),
    [("How do I make a report?", "report.monthly"), ("How do I make a complaint?", "complaint.how")],
)
async def test_live_report_and_complaint_answers_remain_distinct(worker, question, entry_id):
    result = await live_question(worker, Language.ENGLISH, question)
    assert result == {
        "status": "success",
        "question": question,
        "say": for_speech(knowledge_base().by_id[entry_id].say["en"]),
    }


def test_live_question_echo_does_not_authorize_its_amounts():
    facts = Facts()
    facts.add(
        "answer_app_question", {"status": "success", "say": "You received 200 rupees.", "question": "Was it 300?"}
    )
    assert facts.amounts == {Decimal("200")}


async def test_turn_questions_use_ledger_not_a_router(worker):
    repo, _, core = worker
    previous = date(2026, 5, 4)
    store = DiaryRepository(repo)
    await store.add_terms(
        EmploymentTerms(
            terms_id="test_terms",
            user_id=PRINCIPAL.user_id,
            employment_id=DEFAULT_EMPLOYMENT_ID,
            arrangement=PayArrangement.DAILY,
            effective_from=TODAY.replace(day=1),
            rate_pkr=Decimal("1500"),
            payday_day_of_month=7,
        )
    )
    await repo.create_wage_entry(
        WageEntry(
            user_id=PRINCIPAL.user_id,
            entry_id="older_wage",
            source_request_id="previous_turn",
            idempotency_key="older_wage",
            work_date=previous,
            amount_received_pkr=Decimal("800"),
        )
    )
    await store.create_record(
        DiaryRecord(
            user_id=PRINCIPAL.user_id,
            employment_id=DEFAULT_EMPLOYMENT_ID,
            record_id="work_day",
            idempotency_key="work_day",
            kind=RecordKind.WORK_DAY,
            work_date=TODAY,
        )
    )
    await store.create_record(payment_record("today_payment", TODAY, TODAY, "1200"))

    for question, key, expected in (
        ("میری آج کی دیہاڑی کتنی ہے؟", "today_pay", "1,200 روپے"),
        ("How much did I receive this month?", "month_received", "2,000 rupees"),
        ("How much am I owed this month?", "month_outstanding", "1,000 rupees"),
        ("ایس مہینے میں کنے دن کم کیتا؟", "month_attendance", "گنتی 2 اے"),
        ("When was I last paid?", "last_payment", "1,200 rupees. You received it today."),
        ("When is my next payday?", "next_payday", "07-05-2026"),
        ("What is my agreed wage?", "wage", "1,500 rupees"),
        ("What is my name?", "name", "بلال خان"),
        ("What is my city?", "city", "لاہور"),
        ("What is my job?", "occupation", "مستری"),
    ):
        ctx = context()
        request = AgentMessageRequest(session_id="test-session", text=question)
        response = await core.handle_message(PRINCIPAL, request, ctx)
        assert response.results[0].data["knowledge"] == f"mine.{key}"
        assert expected in response.message
        assert ctx.snapshot()["model_calls"] == 0


async def test_unknown_missing_and_unconsented_facts_are_distinct(worker, monkeypatch):
    repo, profile, core = worker
    question = "How much did I get paid today?"
    ctx = context()
    response = await core.handle_message(PRINCIPAL, AgentMessageRequest(session_id="s", text=question), ctx)
    assert "no pay recorded for today" in response.message
    assert response.results[0].data["actions"] == ["record_wage"]

    await repo.upsert_profile(profile.model_copy(update={"consents": {}}), expected_version=None)

    async def cannot_read(*args, **kwargs):
        pytest.fail("a fixed answer or a request without wage consent must never call the ledger")

    monkeypatch.setattr(personal_answers, "wage_inputs", cannot_read)
    result = await live_question(worker, Language.ENGLISH, question)
    assert "Allow access to wage records" in result["say"]
    response = await core.handle_message(PRINCIPAL, AgentMessageRequest(session_id="s", text=question), context())
    assert "Allow access to wage records" in response.message
    fixed = await live_question(worker, Language.ENGLISH, "How do I log out?")
    assert fixed["say"].startswith("Open Profile at the bottom")


async def test_last_payment_can_predate_the_current_month(worker):
    repo, _, core = worker
    paid = date(2026, 4, 27)
    await DiaryRepository(repo).create_record(payment_record("april_payment", date(2026, 4, 22), paid, "850"))
    question = "When was I last paid?"
    response = await core.handle_message(PRINCIPAL, AgentMessageRequest(session_id="s", text=question), context())
    assert "850 rupees. You received it on 27-04-2026." in response.message


async def test_ambiguous_receipts_do_not_become_a_spoken_total(worker):
    repo, _, _ = worker
    await repo.create_wage_entry(
        WageEntry(
            user_id=PRINCIPAL.user_id,
            entry_id="legacy_earnings",
            source_request_id="old_request",
            idempotency_key="old_key",
            work_date=TODAY,
            amount_received_pkr=Decimal("1200"),
        )
    )
    await DiaryRepository(repo).create_record(payment_record("possible_copy", TODAY, TODAY, "1200"))
    result = await live_question(worker, Language.ENGLISH, "How much did I get paid today?")
    assert "may be duplicates" in result["say"]
    assert "1200" not in result["say"]


async def test_a_legal_question_sent_to_the_live_app_tool_reaches_rights(worker, monkeypatch):
    calls = []

    async def rights(self, question, ctx):
        calls.append(question)
        return {"status": "no_verified_answer"}

    monkeypatch.setattr(LiveTools, "_rights", rights)
    question = "Is it legal to deduct my wages?"
    result = await live_question(worker, Language.ENGLISH, question)
    assert calls == [question]
    assert result["status"] == "no_verified_answer"


@pytest.mark.parametrize(
    ("text", "field"),
    [
        ("How much did I get paid yesterday?", TODAY_PAY),
        ("How much did I receive last month?", MONTH_RECEIVED),
        ("How many days did I work this week?", MONTH_ATTENDANCE),
        ("اس مہینے اور گزشتہ ماہ کتنے پیسے ملے؟", MONTH_RECEIVED),
        ("How much was I paid last week?", LAST_PAYMENT),
    ],
)
def test_a_template_never_substitutes_a_different_period(text, field):
    kb = knowledge_base()
    assert kb.fast_match(text) is None
    assert matching_entry(kb, text, f"mine.{field}") is None


async def test_embedding_uses_the_tool_budget_without_consuming_a_router_call(monkeypatch):
    calls = []

    async def embed_content(**payload):
        calls.append(payload)
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[1.0])])

    settings = Settings(ai_provider="vertex", google_cloud_project="test-voice-project")
    client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(embed_content=embed_content)))
    monkeypatch.setattr(semantic, "_CLIENT", client)
    monkeypatch.setattr(semantic, "_CLIENT_PROJECT", settings.google_cloud_project)
    ctx = context()
    assert await semantic.embed_query("Show my records", settings=settings, ctx=ctx) == [1.0]
    assert ctx.snapshot()["tool_calls"] == 1
    assert ctx.snapshot()["model_calls"] == 0
    assert ctx.accounted_model_cost_usd > 0
    for _ in range(ctx.budget.max_tool_calls - 1):
        ctx.charge_tool("get_profile")
    assert await semantic.embed_query("Do not dispatch", settings=settings, ctx=ctx) is None
    assert len(calls) == 1


@pytest.mark.parametrize("case", ["clear", "ambiguous", "timeout", "legal"])
async def test_semantic_lookup_only_overrides_router_on_clear_app_questions(monkeypatch, case):
    question = "What is the legal minimum wage?" if case == "legal" else "What does the amber diamond indicate?"
    request = AgentMessageRequest(session_id="s", text=question)
    assert fast_route(request, question) is None
    ranked = []
    calls = []

    async def match(kb, text, **_):
        assert kb is knowledge_base()
        calls.append(text)
        if case == "timeout":
            await asyncio.sleep(3)
        second = 0.94 if case == "ambiguous" else 0.78
        return [("login.logout", 0.95), ("mine.city", second)]

    monkeypatch.setattr(semantic, "rank_matches", match)
    expected = Intent.LABOUR_RIGHTS if case == "legal" else Intent.GENERAL_HELP
    llm = FakeLLM(
        RoutingDecision(
            primary=IntentCandidate(intent=expected, confidence=0.9),
            detected_language=Language.ENGLISH,
            routed_by="model",
        )
    )
    result, error = await route(
        request, question, Language.ENGLISH, llm, None, history_limit=0, knowledge_matches=ranked
    )
    assert error is None and result.primary.intent == expected
    assert len(llm.calls) == (case != "clear")
    assert calls == ([] if case == "legal" else [question])
    if case == "clear":
        assert result.primary.extracted == {"kb_id": "login.logout"}
    if case == "timeout":
        assert ranked == []
