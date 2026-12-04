from haqmera.assistant.knowledge import knowledge_base, matching_entry
from haqmera.voice.indic_script import has_devanagari_or_gurmukhi, to_urdu_script


def test_devanagari_and_gurmukhi_become_urdu_script() -> None:
    assert to_urdu_script("मेरा नाम क्या है?") == "میرا نام کیا ہے؟"
    assert to_urdu_script("ਮੇਰਾ ਨਾਂ ਕੀ ਹੈ?") == "میرا ناں کی ہے؟"
    assert not has_devanagari_or_gurmukhi(to_urdu_script("मेरी दिहाड़ी कितनी है?"))
    assert to_urdu_script("What is my wage?") == "What is my wage؟"


def test_rewritten_transcripts_find_the_bank_entry() -> None:
    kb = knowledge_base()
    for heard, expected in (
        ("मेरी दिहाड़ी कितनी है?", "mine.wage"),
        ("मैं किस शहर में काम करता हूं?", "mine.city"),
        ("ਮੇਰਾ ਨਾਂ ਕੀ ਹੈ?", "mine.name"),
    ):
        entry = matching_entry(kb, to_urdu_script(heard))
        assert entry is not None and entry.id == expected


def test_misheard_words_respelled_only_for_close_bank_fits() -> None:
    kb = knowledge_base()
    for heard, expected in (
        ("ورپورٹ کیسے بناؤں؟", "report.monthly"),
        (to_urdu_script("ਹਾਜ਼ਰੀ ਕਿਵੇਂ ਲਾਵਾਂ?"), "wage.attendance"),
        (to_urdu_script("رਿپورت ਕਿਵੇਂ ਬਣਾਵਾਂ?"), "report.monthly"),
    ):
        match = kb.best(kb.respell(heard), 0.8)
        assert match is not None and match.entry.id == expected
    for chat in ("بارش کب رکے گی؟", "میرا بھائی کیسا ہے؟", "مجھے کھانا بنانا سکھاؤ"):
        found = kb.best(kb.respell(chat), 0.8)
        assert found is None or found.entry.id == "chat.off_topic"
