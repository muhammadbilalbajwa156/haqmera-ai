"""The orchestrator's product knowledge base: instant, reviewed answers about the app and the worker."""

from decimal import Decimal

import pytest
from fakes import FakeApplier, FakeContext, FakeLLM, FakeRepo

from haqmera.assistant.knowledge import LANGS, answer, knowledge_base, semantic
from haqmera.config import Settings
from haqmera.core.interfaces import Principal
from haqmera.core.orchestrator import build_core
from haqmera.core.routing import fast_route
from haqmera.schemas.common import Intent, Language
from haqmera.schemas.domain import EmploymentInfo, WorkerProfile
from haqmera.schemas.envelope import AgentMessageRequest

WORKER = Principal("worker-a", "dev")
SETTINGS = Settings(ai_provider="disabled")
KB = knowledge_base()


def test_knowledge_base_has_200_reviewed_entries_in_every_language():
    assert len(KB.entries) >= 200
    for entry in KB.entries:
        assert all(entry.say[lang].strip() for lang in LANGS)
        assert len(entry.asks) >= 3


@pytest.mark.parametrize(
    ("question", "entry"),
    [
        ("میرا شہر کون سا ہے؟", "mine.city"),
        ("mera naam kya hai", "mine.name"),
        ("میرا ناں کی اے؟", "mine.name"),
        ("لاگ آؤٹ کیسے ہوتا ہے", "login.logout"),
        ("how can i change my language?", "settings.language"),
        ("حاضری کیویں لاواں؟", "wage.attendance"),
        ("How do I record attendance in the app?", "wage.attendance"),
        ("ایپ وچ ہازری کیوی لاما", "wage.attendance"),
        ("Which city is saved in my profile?", "mine.city"),
        ("Meri profile ki sari maloomat bata dein.", "mine.summary"),
        ("Can I download a copy of all my data, including documents?", "privacy.download"),
        ("Where are the changes that are waiting for my approval?", "pending.what"),
        ("کیا آپ میری شکایت خود بھیجیں گی؟", "complaint.auto"),
        ("ڈائری کہاں ہے؟", "nav.diary"),
    ],
)
def test_clear_questions_are_answered_before_the_model_router(question, entry):
    routed = fast_route(AgentMessageRequest(session_id="s", text=question), question)
    assert routed is not None and routed.primary.intent == Intent.GENERAL_HELP
    assert routed.primary.extracted == {"kb_id": entry}


@pytest.mark.parametrize(
    ("question", "entry_id"),
    [
        ("میرا نا کی ہے", "mine.name"),
        ("میرا ناں کی اے", "mine.name"),
        ("حاضری کی ویلاوا", "wage.attendance"),
        ("ریپورٹ کی میں بناواں", "report.monthly"),
        ("رپورٹ کی میں بناواں", "report.monthly"),
        ("ریپورٹ کیویں بناواں", "report.monthly"),
        ("How do I make a report?", "report.monthly"),
        ("how can I make a report", "report.monthly"),
        ("make report", "report.monthly"),
    ],
)
async def test_voice_transcripts_resolve_before_a_model_or_embedding(question, entry_id, monkeypatch):
    async def unexpected_embedding(*args, **kwargs):
        pytest.fail("a reviewed match should not need an embedding")

    monkeypatch.setattr(semantic, "embed_query", unexpected_embedding)
    found = answer(KB, question, "en")
    assert found is not None and found.entry_id == entry_id
    routed = fast_route(AgentMessageRequest(session_id="s", text=question), question)
    assert routed is not None and routed.primary.intent == Intent.GENERAL_HELP
    assert routed.primary.extracted == {"kb_id": entry_id}
    assert await semantic.rank_matches(KB, question) == [(entry_id, 1.0)]
    assert await semantic.smart_pick(None, KB, question) == entry_id
    assert await semantic.smart_pick(None, KB, question, ranked=[("complaint.how", 0.99)]) == entry_id


@pytest.mark.parametrize(
    "text",
    [
        "کم سے کم اجرت کتنی ہے؟",
        "what is the minimum wage?",
        "میرا شہر لاہور ہے",
        "آج آٹھ سو روپے ملے",
        "میرے حقوق کیا ہیں؟",
    ],
)
def test_law_pay_records_and_statements_are_never_answered_from_the_table(text):
    routed = fast_route(AgentMessageRequest(session_id="s", text=text), text)
    assert routed is None or routed.primary.intent != Intent.GENERAL_HELP
    found = answer(KB, text, "ur")
    assert found is None or found.entry_id is None or not found.entry_id.startswith("mine.")


def test_worker_details_come_from_their_saved_job_or_a_clear_question():
    job = {"district": "لاہور", "province": "punjab", "wage_amount_pkr": "1200", "wage_period": "daily"}
    city = answer(KB, "میرا شہر کیا ہے؟", "ur", {"display_name": "Bilal"}, job)
    assert city.known and city.text == "آپ کا محفوظ شہر لاہور ہے۔"
    wage = answer(KB, "what is my agreed wage?", "en", {}, job)
    assert "1,200 rupees (per day)" in wage.text
    employer = answer(KB, "میرا مالک کون ہے؟", "ur", {}, job)
    assert not employer.known and employer.text.endswith("؟")
    nothing = answer(KB, "میری معلومات بتائیں", "pa", {}, {})
    assert not nothing.known and "تہاڈا ناں کی اے؟" in nothing.text


async def test_the_orchestrator_answers_a_profile_question_without_a_model_call():
    repo = FakeRepo()
    repo.profiles[WORKER.user_id] = WorkerProfile(
        user_id=WORKER.user_id,
        display_name="Bilal",
        preferred_language=Language.URDU,
        language_confirmed=True,
        employment=EmploymentInfo(city="Lahore", agreed_rate_pkr=Decimal("1200")),
    )
    llm = FakeLLM()
    core = build_core(SETTINGS, repo, llm, FakeApplier(repo))
    request = AgentMessageRequest(session_id="s", text="میرا شہر کون سا ہے؟")
    response = await core.handle_message(WORKER, request, FakeContext(WORKER))
    assert response.message == "آپ کا محفوظ شہر لاہور ہے۔"
    assert response.results[0].data["knowledge"] == "mine.city"
    assert not llm.calls


async def test_an_unknown_question_is_admitted_not_guessed():
    repo = FakeRepo()
    repo.profiles[WORKER.user_id] = WorkerProfile(
        user_id=WORKER.user_id, preferred_language=Language.ENGLISH, language_confirmed=True
    )
    from fakes import FakeLLM as Fake

    from haqmera.schemas.envelope import IntentCandidate, RoutingDecision

    route = RoutingDecision(
        primary=IntentCandidate(intent=Intent.GENERAL_HELP, confidence=0.9),
        detected_language=Language.ENGLISH,
        routed_by="model",
    )
    core = build_core(SETTINGS, repo, Fake(route), FakeApplier(repo))
    request = AgentMessageRequest(session_id="s", text="what colour is the moon tonight?")
    response = await core.handle_message(WORKER, request, FakeContext(WORKER))
    assert response.message.startswith("Sorry, I don't have reliable information about that yet.")
    assert response.message.endswith("What would you like to know?")


@pytest.mark.parametrize("selected", list(Language))
@pytest.mark.parametrize("client_selected", [False, True])
async def test_knowledge_reply_uses_selected_language_with_mixed_language_input(selected, client_selected):
    repo = FakeRepo()
    if not client_selected:
        repo.profiles[WORKER.user_id] = WorkerProfile(
            user_id=WORKER.user_id, preferred_language=selected, language_confirmed=True
        )
    llm = FakeLLM()
    core = build_core(SETTINGS, repo, llm, FakeApplier(repo))
    for question, entry_id in (
        ("how do I log out?", "login.logout"),
        ("میرا ناں کی اے؟", "mine.name"),
        ("حاضری کیویں لاواں؟", "wage.attendance"),
    ):
        expected = answer(KB, question, selected.value, entry_id=entry_id)
        assert expected is not None
        request = AgentMessageRequest(
            session_id="s", text=question, client_language=selected if client_selected else None
        )
        reply = await core.handle_message(WORKER, request, FakeContext(WORKER))
        assert reply.results[0].data["knowledge"] == entry_id
        assert reply.language == selected
        assert reply.message == expected.text
    assert not llm.calls


def test_a_summary_with_nothing_saved_asks_to_start_the_profile():
    empty = answer(KB, "میری معلومات بتائیں", "ur", {"preferred_language": "ur"}, None)
    assert not empty.known and empty.text.endswith("آپ کا نام کیا ہے؟")


def test_saved_wage_retains_paisa():
    answer_with_paisa = answer(
        KB, "what is my agreed wage?", "en", {}, {"wage_amount_pkr": "1200.50", "wage_period": "daily"}
    )
    assert answer_with_paisa is not None and "1,200.50 rupees (per day)" in answer_with_paisa.text
