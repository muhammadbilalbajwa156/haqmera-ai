"""Regression checks for the multilingual product catalogue."""

from haqmera.assistant.knowledge import HELP_THRESHOLD, LANGS, answer, knowledge_base, tokens
from haqmera.assistant.knowledge.entries_faq import FAQ


def test_every_catalogue_ask_resolves_to_its_own_entry():
    kb = knowledge_base()
    assert len(kb.entries) >= 500
    assert sum(len(entry.asks) for entry in kb.entries) >= 2_000

    signatures: dict[frozenset[str], str] = {}
    problems: list[str] = []
    for entry in kb.entries:
        assert len(entry.asks) >= 6, entry.id
        for ask in entry.asks:
            signature = frozenset(tokens(ask))
            previous = signatures.setdefault(signature, entry.id)
            if previous != entry.id:
                problems.append(f"{entry.id} and {previous} share the matching words for {ask!r}")
            match = kb.best(ask, HELP_THRESHOLD)
            actual = match.entry.id if match else None
            if actual != entry.id:
                problems.append(f"{ask!r} resolved to {actual!r} instead of {entry.id!r}")

    assert not problems, "\n".join(problems)


def test_faq_supplies_three_spoken_answers_and_real_navigation_actions():
    kb = knowledge_base()
    for entry in FAQ:
        assert set(entry.say) == set(LANGS)
        assert all(entry.say[language].strip() for language in LANGS)

    samples = (
        ("حاضری کی پوری فہرست کیسے کھولوں؟", "ur", "faq.diary.attendance_all", "attendance"),
        ("how do i choose a different month in Diary", "en", "faq.diary.month_picker", "wage_history"),
        ("ثبوتاں دا ذخیرہ کتھے اے؟", "pa", "faq.evidence.vault", "complaint"),
        ("where is the Official sources list", "en", "faq.rights.sources", "rights"),
    )
    for ask, language, entry_id, action in samples:
        result = answer(kb, ask, language)
        assert result is not None
        assert result.entry_id == entry_id
        assert result.text == kb.by_id[entry_id].say[language]
        assert result.action == action


def test_legal_question_leaves_fast_routing_available_to_the_rights_helper():
    kb = knowledge_base()
    ask = "what is the minimum wage?"
    assert kb.fast_match(ask) is None

    result = answer(kb, ask, "en")
    assert result is not None
    assert result.action == "rights"
    assert "reviewed legal sources" in result.text
