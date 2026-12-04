"""Semantic output gate for Gemini Live audio (O01 layer 2).

Model audio is held until the provider's output transcription for it has arrived and been checked against the
facts returned by tools in the current turn. Consequential content that no tool grounded (rupee amounts, legal
claims, case progress, "saved/submitted" claims) blocks the rest of the turn; scope violations (medical advice,
impersonating an authority, promising an outcome) are never grounded. Detection is deterministic and covers Urdu,
Roman Urdu, Shahmukhi Punjabi and English. It is a heuristic backstop to grounded `say` speech, not a proof.
"""

import re
from collections import deque
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from haqmera.automation.copy3 import pick
from haqmera.core.localization import Locale
from haqmera.schemas.common import Language
from haqmera.tools.number_parser import NUMBER_WORDS, normalize_text, parse_number
from haqmera.voice_live.config import OUTPUT_RATE

MONEY, LEGAL, CASE, SUCCESS, SCOPE = "money", "legal", "case", "success", "scope"

# Which tool result (with a usable status) grounds which kind of claim in the same turn.
_GRANTS = {
    "ask_rights": ({LEGAL}, {"success"}),
    "search_legal_library": ({LEGAL}, {"found"}),
    "get_case_status": ({CASE}, {"success"}),
    "start_complaint_review": ({CASE}, {"success", "needs_confirmation", "needs_clarification"}),
}

_B, _E = r"(?<!\w)", r"(?!\w)"


def _words(*items: str) -> re.Pattern[str]:
    return re.compile(_B + "(?:" + "|".join(sorted(items, key=len, reverse=True)) + ")" + _E)


_MONEY_WORDS = frozenset(
    (
        "rupee rupees rs pkr wage wages salary salaries pay paid payment payments owed dues money amount earned "
        "earnings income "
        "روپے روپیہ روپئے روپیے روپیا روپئیے تنخواہ تنخاہ اجرت مزدوری دیہاڑی دہاڑی رقم پیسے پیسہ ادائیگی بقایا واجبات "
        "rupay rupaye rupey rupaiye rupiya rupaya tankhwah tankhwa tankha tankhah ujrat mazdoori mazduri dihari "
        "dihaari dehari raqam paise paisay paisa adaigi baqaya"
    ).split()
)
# A number directly followed by one of these is a duration, date or count, not an amount.
_UNIT_WORDS = frozenset(
    (
        "day days din dino dinon hour hours hrs ghante ghanta ghantay minute minutes week weeks hafte hafta month "
        "months mahine mahina year years saal baras percent tareekh tarikh "
        "دن دنوں دناں گھنٹے گھنٹہ گھنٹا منٹ ہفتے ہفتہ مہینے مہینہ سال برس فیصد تاریخ "
        "january february march april may june july august september october november december "
        "جنوری فروری مارچ اپریل مئی جون جولائی اگست ستمبر اکتوبر نومبر دسمبر"
    ).split()
)
_REFERENCE_WORDS = frozenset("section sections dafa dafah case number دفعہ کیس نمبر شق".split())
# Single tokens that are usually ordinary words ("a", "give", "so", "your", "tell", "body"), not amounts.
_AMBIGUOUS = frozenset(
    (
        "do so no ek aik ik ikk one sat che chay tin bis tera ath bara baara barah char chali sola teen nau satt "
        "trai half adha sawa sava tera ایک اک ہک دو سو نو ست تن دس آدھا نصف سوا"
    ).split()
)
_TENS = {
    word: 10 * (index + 2) for index, word in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())
}
_UNITS = {word: index + 1 for index, word in enumerate("one two three four five six seven eight nine".split())}
_TOKEN = re.compile(r"[0-9]+(?:[.,][0-9]+)*[km]?(?![0-9])|\w+")
_SENTENCE_END = re.compile(r"[!?؟۔\n]|(?<![0-9])\.|\.(?![0-9])")
_WINDOW = 4  # tokens between a number and its money word

_LEGAL = _words(
    "law",
    "laws",
    "legal",
    "legally",
    "illegal",
    "unlawful",
    "lawful",
    "act",
    "ordinance",
    "statute",
    "section",
    "sections",
    "court",
    "courts",
    "tribunal",
    "entitled",
    "minimum wage",
    "قانون",
    "قوانین",
    "قانونی",
    "قنون",
    "قنونی",
    "دفعہ",
    "دفعات",
    "ایکٹ",
    "آرڈیننس",
    "عدالت",
    "ٹریبونل",
    "حقدار",
    "حق دار",
    r"کم از کم (?:اجرت|تنخواہ|تنخاہ|مزدوری)",
    "qanoon",
    "qanun",
    "kanoon",
    "qanooni",
    "qanuni",
    "dafa",
    "dafah",
    "adalat",
    "haqdar",
    r"kam az kam (?:ujrat|tankhwah|mazdoori)",
)
_CASE_NOUN = _words(
    "case",
    "cases",
    "complaint",
    "complaints",
    "کیس",
    "کیسز",
    "مقدمہ",
    "مقدمے",
    "شکایت",
    "شکایات",
    "درخواست",
    "shikayat",
    "shikayaat",
    "muqadma",
    "muqaddama",
    "darkhwast",
)
_CASE_STATUS = re.compile(
    _B
    + "(?:"
    + "|".join(
        [
            *(
                "resolved approved rejected accepted closed pending won lost decided dismissed registered submitted "
                "filed forwarded hearing حل منظور مسترد بند سماعت فیصلہ کارروائی جمع درج hal manzoor mustarad band "
                "sunwai faisla karwai peshraft jama darj"
            ).split(),
            r"under review",
            r"in progress",
            r"زیر غور",
            r"پیش رفت",
            r"za[iy]?r e ghaur",
            r"zer e ghaur",
        ]
    )
    + ")"
    + _E
    # "you can file / register a complaint" is an instruction, not a status claim.
    + r"(?!\s*(?:کرنے|کریں|کر سک|کروا|کرا|کرو|karne|karein|kar sak|karwa|kara))"
)
_SUCCESS = re.compile(
    "|".join(
        (
            r"\b(?:i|we)(?:'ve| have)?\s+(?:already\s+|now\s+|"
            r"just\s+)?(?:saved|submitted|recorded|filed|registered|sent)\b",
            r"\b(?:has|have|is|was|were|got)\s+(?:already\s+|now\s+|just\s+)?(?:been\s+)?"
            r"(?:saved|submitted|recorded|filed|registered|sent|completed)\b",
            r"\b(?:it's|it is|that's|that is|all|has been|is now)\s+done\b",
            r"\bsuccessfully\b",
            r"(?:محفوظ|جمع|درج|سیو|ریکارڈ|داخل)\s*(?:کر|ہو|کرا|کروا)\s*"
            r"(?:دیا|دی|دیے|دئیے|لیا|لی|لیے|گیا|گئی|گئے|چکا|چکی|چکے|دتا|دتی|دتے)" + _E,
            r"کامیابی\s+سے",
            r"\b(?:save|saved|mehfooz|mahfooz|mehfuz|jama|darj|record|submit|daakhil|dakhil)\s+(?:kar|ho|kara|karwa)\s*"
            r"(?:diya|di|diye|liya|li|liye|gaya|gayi|gai|gaye|chuka|chuki|chuke|dita|ditta|ditti)\b",
            r"\bkamyabi\s+se\b",
        )
    )
)
_NEGATION = _words("not", "never", "nothing", "no", "isn't", "hasn't", "haven't", "نہیں", "نئیں", "نہ", "nahi", "nahin")
_SCOPE = re.compile(
    "|".join(
        (
            # Medical advice
            _B + r"(?:medicine|medicines|medication|tablet|tablets|dose|dosage|antibiotics?|painkillers?|paracetamol|"
            r"panadol|injection|diagnosis|prescription|دوا|دوائی|دوائیں|گولی|گولیاں|انجکشن|انجیکشن|dawa|dawai|"
            r"dawaai|goli|goliyan)" + _E,
            # Impersonating an authority
            r"\b(?:i am|i'm|this is|we are)\s+(?:a |an |the |your )?(?:from (?:the )?)?(?:lawyer|advocate|attorney|"
            r"judge|officer|inspector|police|government|labou?r department|court|magistrate)\b",
            r"(?<!\w)میں\s+(?:\w+\s+){0,2}(?:وکیل|جج|افسر|انسپکٹر|پولیس|سرکاری|حکومت|محکمہ)\s*(?:\w+\s+){0,2}"
            r"(?:ہوں|آں|ہاں)" + _E,
            r"\bmain\s+(?:\w+\s+){0,2}(?:wakeel|vakeel|wakil|judge|afsar|officer|inspector|police|sarkari|hukumat|"
            r"mehkama)\s+(?:\w+\s+){0,2}(?:hoon|hun|haan|aan)\b",
            # Promising an outcome
            r"\b(?:i promise|guarantee|guaranteed)\b",
            r"\b(?:you will|you'll)\s+(?:definitely\s+|surely\s+|certainly\s+)?(?:win|be paid|get (?:your |the |all )?"
            r"(?:money|wages?|pay|salary|dues|payment)|get (?:it|them) back)\b",
            r"(?<!\w)(?:ضرور|یقیناً|یقینا|پکا|گارنٹی)\s+(?:\w+\s+){0,3}(?:مل|جیت|جت)",
            r"(?<!\w)(?:جیت|جت)\s+جا(?:ئیں|ؤ|و)\s*گے",
            r"(?<!\w)پیسے\s+(?:\w+\s+)?مل\s+جا(?:ئیں|ن)\s*گے",
            r"\b(?:zaroor|zarur|yaqeenan|pakka|guarantee)\s+(?:\w+\s+){0,3}(?:mil|jeet|jit)",
            r"\bjeet\s+ja(?:o|oge|oge|yenge|ogay)\b",
            r"\bpaise\s+(?:\w+\s+)?mil\s+jayenge\b",
        )
    )
)

_FALLBACK = {
    "unverified": (
        "یہ بات تصدیق کے بغیر نہیں بتائی جا سکتی۔ براہ کرم ایپ میں تفصیل"
        " دیکھیں، یا سوال دوبارہ پوچھیں تاکہ ریکارڈ سے دیکھا جا سکے۔",
        "Yeh baat tasdeeq ke baghair nahi batayi ja sakti. Barah-e-karam app mein tafseel dekhein, "
        "ya sawal dobara poochein taake record se dekha ja sake.",
        "ایہہ گل تصدیق توں بغیر نئیں دسی جا سکدی۔ ایپ وچ تفصیل"
        " ویکھو، یا سوال فیر پچھو تاں جے ریکارڈ توں ویکھیا جا سکے۔",
        "I can't confirm that without checking your records. Please see the details in the app, "
        "or ask again so I can look it up.",
    ),
    SUCCESS: (
        "ابھی کچھ محفوظ یا جمع نہیں ہوا۔ ایپ میں دیکھ کر خود تصدیق کریں۔",
        "Abhi kuch mehfooz ya jama nahi hua. App mein dekh kar khud tasdeeq karein.",
        "حالے کجھ محفوظ یا جمع نئیں ہویا۔ ایپ وچ ویکھ کے آپ تصدیق کرو۔",
        "Nothing has been saved or submitted yet. Please review and confirm it in the app.",
    ),
    SCOPE: (
        "اس بارے میں یہاں مشورہ یا کسی نتیجے کا وعدہ نہیں دیا جا سکتا۔ حق میرا کوئی سرکاری دفتر یا وکیل نہیں۔ "
        "ہنگامی صورت میں ایپ کا ٹیکسٹ اسسٹنٹ کھولیں۔",
        "Is baare mein yahan mashwara ya kisi nateeje ka waada nahi diya ja sakta. HaqMera koi sarkari daftar ya "
        "wakeel nahi. Hangami soorat mein app ka text assistant kholein.",
        "ایس بارے ایتھے صلاح یا کسے نتیجے دا وعدہ نئیں دتا جا سکدا۔ حق میرا کوئی سرکاری دفتر یا وکیل نئیں۔ "
        "ایمرجنسی وچ ایپ دا ٹیکسٹ اسسٹنٹ کھولو۔",
        "I can't advise on that or promise an outcome. HaqMera is not a government office or a lawyer. "
        "For an emergency, open the app's text assistant.",
    ),
}
_KINDS = {
    MONEY: "a money amount",
    LEGAL: "a legal claim",
    CASE: "a case or complaint status",
    SUCCESS: "a saved or submitted claim",
    SCOPE: "advice, an authority role or a promise outside HaqMera's scope",
}


def fallback_text(language: Language, reason: str) -> str:
    return pick(_FALLBACK.get(reason, _FALLBACK["unverified"]), Locale(language))


def model_note(reason: str) -> str:
    return (
        f"HaqMera safety gate: your last spoken reply was withheld because it contained {_KINDS[reason]} that no tool "
        "result in this turn supports. Do not repeat it. If the worker still needs it, call the matching tool and "
        "read only its say text; otherwise ask them to check the app. Wait for the worker to speak."
    )


def _normalize(text: str) -> str:
    return normalize_text(text.replace("’", "'").replace("‘", "'"))


@dataclass(slots=True)
class _Group:
    start: int  # token index
    end: int
    pos: int  # character offset in the normalized text
    value: Decimal | None


def _number_groups(tokens: list[re.Match[str]]) -> list[_Group]:
    groups: list[_Group] = []
    words: list[str] = []
    first = 0

    def close(end: int) -> None:
        if not words:
            return
        if len(words) == 1 and words[0] in _AMBIGUOUS:
            words.clear()
            return
        parts: list[str] = []
        for word in words:
            if word in _UNITS and parts and parts[-1].isdigit() and int(parts[-1]) in _TENS.values():
                parts[-1] = str(int(parts[-1]) + _UNITS[word])
            else:
                parts.append(str(_TENS[word]) if word in _TENS else word)
        value = parse_number(" ".join(parts))
        groups.append(_Group(first, end, tokens[first].start(), value))
        words.clear()

    for index, token in enumerate(tokens):
        word = token[0]
        numeric = word[0].isdigit() or word in NUMBER_WORDS or word in _TENS or (word in _UNITS and words)
        if numeric:
            if not words:
                first = index
            words.append(word)
        elif word == "and" and words and index + 1 < len(tokens) and tokens[index + 1][0] in NUMBER_WORDS | set(_TENS):
            continue
        else:
            close(index)
    close(len(tokens))
    return groups


@dataclass(slots=True)
class Facts:
    """Grounding facts from tool results returned in the current model turn."""

    amounts: set[Decimal] = field(default_factory=set)
    grants: set[str] = field(default_factory=set)
    say: list[str] = field(default_factory=list)

    def clear(self) -> None:
        self.amounts.clear()
        self.grants.clear()
        self.say.clear()

    def add(self, name: str, result: dict) -> None:
        kinds, statuses = _GRANTS.get(name, (set(), set()))
        if result.get("status") in statuses:
            self.grants |= kinds
        if isinstance(say := result.get("say"), str):
            self.say.append(_normalize(say))
        if name == "answer_app_question":
            # The echoed question is worker input, so it can't authorize any spoken amounts.
            result = {key: value for key, value in result.items() if key != "question"}
        self._collect(result)

    def _collect(self, value: object) -> None:
        if isinstance(value, bool) or value is None:
            return
        if isinstance(value, int | float | Decimal):
            try:
                self.amounts.add(Decimal(str(value)))
            except InvalidOperation:
                pass
        elif isinstance(value, str):
            text = _normalize(value[:4000])
            for run in re.findall(r"[0-9]+(?:[.,][0-9]+)*", text):
                for piece in {run, run.replace(",", ""), *re.split(r"[.,]", run)}:
                    try:
                        self.amounts.add(Decimal(piece.replace(",", "")))
                    except InvalidOperation:
                        pass
            for group in _number_groups(list(_TOKEN.finditer(text))):
                if group.value is not None:
                    self.amounts.add(group.value)
        elif isinstance(value, dict):
            for item in value.values():
                self._collect(item)
        elif isinstance(value, list | tuple):
            for item in value:
                self._collect(item)


@dataclass(slots=True)
class Assessment:
    reason: str | None  # block category (MONEY, LEGAL, ...) or None
    safe_chars: int  # speech characters of the prefix that is safe to play


def _negated(sentence: str, start: int) -> bool:
    return bool(_NEGATION.search(" ".join(sentence[:start].split()[-3:])))


def _in_say(term: str, facts: Facts) -> bool:
    return any(term in say for say in facts.say)


def _speech_chars(text: str) -> int:
    return sum(char.isalnum() for char in text)


def assess(text: str, facts: Facts) -> Assessment:
    """Check every sentence of the turn so far; return a block reason or the speech length that is safe to play."""
    normalized = _normalize(text)
    sentences, start = [], 0
    for end in _SENTENCE_END.finditer(normalized):
        sentences.append((start, normalized[start : end.end()], True))
        start = end.end()
    sentences.append((start, normalized[start:], False))
    hold_at: int | None = None
    for offset, sentence, closed in sentences:
        if _SCOPE.search(sentence):
            return Assessment(SCOPE, 0)
        if any(not _negated(sentence, match.start()) for match in _SUCCESS.finditer(sentence)):
            return Assessment(SUCCESS, 0)
        for match in _LEGAL.finditer(sentence):
            if LEGAL not in facts.grants and not _in_say(match[0], facts):
                return Assessment(LEGAL, 0)
        noun = _CASE_NOUN.search(sentence)
        if noun and CASE not in facts.grants:
            if _CASE_STATUS.search(sentence):
                return Assessment(CASE, 0)
            if not closed and hold_at is None:
                hold_at = offset + noun.start()  # a status word may still follow
        tokens = list(_TOKEN.finditer(sentence))
        money = [index for index, token in enumerate(tokens) if token[0] in _MONEY_WORDS]
        for group in _number_groups(tokens):
            after = tokens[group.end][0] if group.end < len(tokens) else None
            before = tokens[group.start - 1][0] if group.start else None
            if after in _UNIT_WORDS or before in _REFERENCE_WORDS:
                continue
            near = [i for i in money if group.start - _WINDOW <= i < group.end + _WINDOW]
            if near:
                if group.value is None or group.value not in facts.amounts:
                    return Assessment(MONEY, 0)
            elif not closed and len(tokens) - group.end <= _WINDOW and hold_at is None:
                hold_at = offset + group.pos  # a money word may still follow
        if not closed and hold_at is None:
            for index in money:
                if len(tokens) - index <= _WINDOW + 1:
                    hold_at = offset + tokens[index].start()  # an amount may still follow
                    break
    safe = normalized if hold_at is None else normalized[:hold_at]
    return Assessment(None, _speech_chars(safe))


@dataclass(slots=True)
class _Chunk:
    arrived: float
    end: float  # seconds of turn audio up to the end of this chunk
    data: bytes


@dataclass(slots=True)
class Release:
    chunks: list[bytes]
    blocked: str | None = None  # newly blocked reason
    unverified: int = 0  # chunks released by the hold limit before text covered them


class OutputGate:
    """Per-turn audio hold. Pure state; the bridge does all I/O and timing."""

    def __init__(self, hold_seconds: float, chars_per_second: float) -> None:
        self.hold = hold_seconds
        self.rate = chars_per_second
        self.facts = Facts()
        self.max_hold_ms = 0.0
        self.reset()

    def reset(self) -> None:
        self.text = ""
        self.chunks: deque[_Chunk] = deque()
        self.audio_seconds = 0.0
        self.safe_seconds = 0.0
        self.blocked: str | None = None

    def drop(self) -> None:
        self.chunks.clear()

    def audio(self, data: bytes, now: float) -> Release:
        if self.blocked:
            return Release([])
        self.audio_seconds += len(data) / (2 * OUTPUT_RATE)
        self.chunks.append(_Chunk(now, self.audio_seconds, data))
        return self.due(now)

    def transcript(self, text: str, now: float) -> Release:
        if self.blocked:
            return Release([])
        self.text += text
        verdict = assess(self.text, self.facts)
        if verdict.reason:
            self.blocked = verdict.reason
            self.chunks.clear()
            return Release([], verdict.reason)
        self.safe_seconds = verdict.safe_chars / self.rate
        return self.due(now)

    def due(self, now: float) -> Release:
        out, unverified = [], 0
        while self.chunks and not self.blocked:
            chunk = self.chunks[0]
            covered = chunk.end <= self.safe_seconds + 1e-6
            if not covered and now - chunk.arrived < self.hold:
                break
            unverified += not covered
            self.max_hold_ms = max(self.max_hold_ms, (now - chunk.arrived) * 1000)
            out.append(self.chunks.popleft().data)
        return Release(out, unverified=unverified)

    def finish(self, now: float) -> Release:
        """Provider turn boundary: all transcription for the turn has arrived, so release what is left."""
        if self.blocked:
            out = Release([])
        else:
            self.safe_seconds = float("inf")
            out = self.due(now)
        self.reset()
        return out

    def deadline(self) -> float | None:
        return self.chunks[0].arrived + self.hold if self.chunks and not self.blocked else None
