"""Turn worker input into bounded, names-free search terms."""

import re
from dataclasses import dataclass

from haqmera.legal.jurisdiction import jurisdictions_in_question
from haqmera.legal.library.config import LegalLibrarySettings
from haqmera.legal.library.sources import CODE, DOCUMENTS, NOTICE
from haqmera.schemas.rights import Jurisdiction
from haqmera.tools.number_parser import normalize_text

_PAYMENT = "pb-payment-wages"
_MINIMUM = "pb-minimum-wages-act"
_URL_OR_EMAIL = re.compile(r"\b(?:https?://|www\.)\S+|\S+@\S+", re.I)
_SECTION = re.compile(
    r"(?:\b(?:sections?|sec|dafa|dafaah|dhara|دفعہ|شق)\.?\s+|§\s*)"
    r"([0-9]{1,3}[a-z]?)\b(?:\s*\(\s*([0-9]{1,3}|[a-z])\s*\))?(\s*\()?"
)
_SOURCE_ALIASES = {
    CODE: ("labour code", "labor code", "لیبر کوڈ", "labour qanoon 2026"),
    _PAYMENT: ("payment of wages act", "payment of wages 1936", "ادائیگی اجرت ایکٹ"),
    _MINIMUM: ("minimum wages act", "minimum wage act", "کم از کم اجرت ایکٹ"),
    NOTICE: ("notification", "gazette notice", "نوٹیفکیشن", "ishtihar"),
}
_SOURCE_QUERY = {
    CODE: "Punjab Labour Code 2026",
    _PAYMENT: "Payment of Wages Act 1936",
    _MINIMUM: "Punjab Minimum Wages Act 2019",
    NOTICE: "Punjab minimum wage notification 2025",
}


# These are retrieval terms and candidate locations, with no interpretation of what the law provides.
# An address without a subsection means any block in the section.
@dataclass(frozen=True, slots=True)
class Topic:
    aliases: tuple[str, ...]
    terms: str
    targets: tuple[tuple[str, str, str], ...] = ()


_TOPICS = (
    Topic(
        (
            "wage period",
            "wage periods",
            "pay period",
            "اجرت کی مدت",
            "تنخواہ کی مدت",
            "مزدوری دی مدت",
            "ujrat ki muddat",
            "tankhwa ki muddat",
            "wage period kitna",
            "pay period kinna",
        ),
        "fixation of wage periods",
        ((_PAYMENT, "4", "2"), (_PAYMENT, "4", "1"), (CODE, "165", "4")),
    ),
    Topic(
        (
            "late payment",
            "delayed wages",
            "delayed payment",
            "unpaid wages",
            "late wages",
            "pay nahi mili",
            "tankhwa der se",
            "ujrat mein takheer",
            "tankhwa waqt par nahi",
            "ادا نہیں",
            "اجرت میں تاخیر",
            "تنخواہ دیر سے",
            "تنخواہ نہیں ملی",
            "مزدوری دیر نال",
            "دیہاڑی نئیں ملی",
        ),
        "delay in payment of wages claims",
        ((_PAYMENT, "15", "2"), (_PAYMENT, "15", "1"), (_PAYMENT, "5", "1"), (CODE, "338", "")),
    ),
    Topic(
        (
            "final wages due",
            "final wages",
            "final pay",
            "termination pay",
            "earned wages after dismissal",
            "naukri se nikal",
            "naukri khatam",
            "نوکری سے نکال",
            "نوکری ختم",
            "کم توں کڈھ",
        ),
        "time of payment of wages employment terminated",
        ((_PAYMENT, "5", "2"), (CODE, "165", "12")),
    ),
    Topic(
        (
            "time of payment",
            "payment date",
            "payment deadline",
            "when must wages",
            "when should wages",
            "payday",
            "wages due",
            "pay due",
            "kab milegi",
            "kab deni",
            "کب ادا",
            "کب مل",
            "ادائیگی کا وقت",
            "کدوں مل",
            "کدوں ادا",
            "پیسے کدوں",
        ),
        "time of payment of wages seventh tenth day",
        ((_PAYMENT, "5", "1"), (CODE, "165", "11")),
    ),
    Topic(
        ("overtime limit", "overtime limits", "maximum overtime", "اوور ٹائم کی حد", "overtime ki had"),
        "Punjab Labour Code overtime hours limit",
        ((CODE, "179", "1"),),
    ),
    Topic(
        (
            "overtime",
            "over time",
            "extra hours",
            "اوور ٹائم",
            "اضافی گھنٹے",
            "اضافی گھنٹوں",
            "ودھو گھنٹے",
            "ودھ گھنٹے",
            "ودھو گھنٹیاں",
            "izafi ghante",
            "wadhu ghante",
        ),
        "Punjab Labour Code overtime rate hourly remuneration",
        ((CODE, "179", "3"), (CODE, "179", "2"), (CODE, "179", "1")),
    ),
    Topic(
        (
            "minimum wage",
            "minimum wages",
            "minimum pay",
            "minimum salary",
            "کم از کم اجرت",
            "کم سے کم اجرت",
            "کم از کم تنخواہ",
            "کم از کم مزدوری",
            "کم از کم دیہاڑی",
            "کم سے کم دیہاڑی",
            "گھٹ توں گھٹ مزدوری",
            "گھٹ توں گھٹ دیہاڑی",
            "kam az kam ujrat",
            "kam az kam tankhwa",
            "kam az kam tankhwah",
            "kam az kam mazdoori",
            "kam se kam ujrat",
            "ghat ton ghat mazdoori",
            "kam se kam dihari",
        ),
        "Punjab minimum wage rates notification",
        ((NOTICE, "", ""), (_MINIMUM, "11", "1"), (_MINIMUM, "6", ""), (CODE, "165", "1")),
    ),
    Topic(
        (
            "damage deduction",
            "damage or loss",
            "deduction for damage",
            "katoti nuqsan",
            "نقصان کی کٹوتی",
            "نقصان تے کٹوتی",
        ),
        "deductions for damage or loss",
        ((_PAYMENT, "10", ""), (CODE, "171", "")),
    ),
    Topic(
        (
            "housing deduction",
            "food deduction",
            "transport deduction",
            "accommodation",
            "رہائش کی کٹوتی",
            "کھانے کی کٹوتی",
            "khane ki katoti",
            "rehayish ki katoti",
        ),
        "deductions accommodation food transport facility",
        ((NOTICE, "2", ""), (_PAYMENT, "11", ""), (CODE, "172", "")),
    ),
    Topic(
        ("deductions", "deduction", "کٹوتی", "katoti", "katauti", "tankhwa kat", "تنخواہ کاٹ", "مزدوری کٹ"),
        "deductions which may be made from wages",
        ((_PAYMENT, "7", "2"), (_PAYMENT, "7", "1"), (CODE, "168", "")),
    ),
    Topic(
        ("annual leave", "paid leave", "سالانہ چھٹی", "salana chutti", "سال دی چھٹی"),
        "annual leave",
        ((CODE, "192", "1"),),
    ),
    Topic(
        ("sick leave", "بیماری کی چھٹی", "bemari ki chutti", "بیماری دی چھٹی"),
        "paid sick leave",
        ((CODE, "193", "1"),),
    ),
    Topic(("rest break", "lunch break", "آرام کا وقفہ", "aram ka waqfa", "آرام دا وقفہ"), "intervals for rest"),
    Topic(("weekly rest", "weekly holiday", "ہفتہ وار چھٹی", "hafte ki chutti"), "weekly rest day"),
    Topic(
        ("work hours", "working hours", "duty hours", "کام کے اوقات", "کم دے گھنٹے", "kaam ke ghante"),
        "normal working hours",
    ),
    Topic(("child labour", "child labor", "بچوں سے مزدوری", "bachon ki mazdoori", "بچیاں توں کم"), "child labour"),
    Topic(
        ("forced labour", "forced labor", "bonded labour", "جبری مشقت", "jabri mushaqqat", "جبری کم"),
        "forced bonded labour",
    ),
    Topic(
        ("domestic worker", "domestic work", "گھریلو ملازم", "گھریلو کام", "gharelu mazdoor", "گھریلو کم"),
        "domestic workers employment",
    ),
    Topic(
        ("employment agreement", "employment contract", "ملازمت کا معاہدہ", "naukri ka muahida", "کم دا معاہدہ"),
        "employment agreement contract",
    ),
    Topic(
        ("equal pay", "equal wages", "برابر اجرت", "barabar ujrat", "برابر مزدوری"), "equal wages work of equal value"
    ),
    Topic(
        ("wage claim", "wage complaint", "اجرت کی شکایت", "ujrat ki shikayat", "مزدوری دی شکایت"),
        "claims arising payment of wages",
    ),
    Topic(("commencement", "come into force", "nafiz", "نفاذ", "لاگو"), "commencement official gazette"),
    Topic(("appeal", "appeals", "اپیل", "apeel"), "appeal"),
    Topic(("fines", "fine", "جرمانہ", "jurmana"), "fines wages"),
)

_FOCUS = frozenset(
    """
    accommodation adolescent adolescents agreement annual appeal apprentice apprentices apprenticeship arbitration
    arrears ascertain
    bargaining benefit board bonded bonus break casual child children closure collective committee compensation
    complaint complaints conditions construction contract contractual contractor contributions court day days death
    deduction deductions delay differential disability discrimination dismissal dispute domestic dues duty earnings
    employment equal establishments evidence exemption factory factories fees fine fines forced gratuity guardian
    gate hazard hazardous holiday holidays hours industrial injury inspection inspector insurance jurisdiction
    labour labor
    layoff leave licence limitation maternity medical mine minimum monthly notice notification occupational overtime
    payment pension piece platform premises procedure prosecution public purposes quarantine rates records regulation
    reinstatement remuneration repeal representation rest retirement rules safety salary schedule seasonal
    security services shift sick social subcontractor substitute suspension tenancy termination time trade transfer
    transport
    tribunal union unlawful wages wage weekly welfare work worker workers workplace
    """.split()
)


# Public legal terms used for novel combinations outside the full-phrase matches.
_LOCAL_TERMS = {
    "ادائیگی": "payment",
    "adaigi": "payment",
    "اجرت": "wages",
    "ujrat": "wages",
    "مزدوری": "wages",
    "mazdoori": "wages",
    "تنخواہ": "wages",
    "tankhwa": "wages",
    "tankhwah": "wages",
    "دیہاڑی": "wages",
    "dihari": "wages",
    "dehari": "wages",
    "نوٹس": "notice",
    "چھٹی": "leave",
    "chutti": "leave",
    "زچگی": "maternity",
    "zachgi": "maternity",
    "قرنطینہ": "quarantine",
    "برطرفی": "dismissal",
    "barkhastgi": "dismissal",
    "ملازمت": "employment",
    "mulazmat": "employment",
    "معاہدہ": "contract",
    "muahida": "contract",
    "moahida": "contract",
    "معاوضہ": "compensation",
    "muawza": "compensation",
    "حادثہ": "injury",
    "حادثے": "injury",
    "چوٹ": "injury",
    "hadsa": "injury",
    "کارخانہ": "factory",
    "کارخانے": "factory",
    "karkhana": "factory",
    "انشورنس": "insurance",
    "بیمہ": "insurance",
    "پینشن": "pension",
    "یونین": "union",
    "انجمن": "union",
    "امتیاز": "discrimination",
    "امتیازی": "discrimination",
    "imtiaz": "discrimination",
    "حفاظت": "safety",
    "hifazat": "safety",
    "معائنہ": "inspection",
    "muaina": "inspection",
    "معذوری": "disability",
    "mazoori": "disability",
    "شکایت": "complaint",
    "shikayat": "complaint",
    "ثبوت": "evidence",
    "saboot": "evidence",
    "عدالت": "court",
    "adalat": "court",
    "ٹریبونل": "tribunal",
    "انتقال": "death",
    "وفات": "death",
    "wafat": "death",
    "کان": "mine",
    "کانوں": "mine",
    "shaagird": "apprentice",
    "شاگرد": "apprentice",
    "متبادل": "substitute",
    "بندش": "closure",
    "گیٹ": "gate",
}


def tokens(value: str) -> tuple[str, ...]:
    value = normalize_text(value).translate(str.maketrans("يك", "یک")).replace("ـ", "")
    return tuple(re.findall(r"[^\W_]+", value))


def _contains(words: str, alias: str) -> bool:
    return f" {' '.join(tokens(alias))} " in words


@dataclass(frozen=True, slots=True)
class SearchPlan:
    query: str
    source_id: str | None
    section: str | None
    targets: tuple[tuple[str, str, str], ...]
    focus: frozenset[str]
    year: int | None
    subsection: str | None = None

    def allows(self, source_id: str, section: str, subsection: str) -> bool:
        if self.source_id and source_id != self.source_id:
            return False
        if self.section:
            return section == self.section and (self.subsection is None or subsection == self.subsection)
        return not self.targets or any(
            source_id == source and section == number and (not sub or subsection == sub)
            for source, number, sub in self.targets
        )


def make_plan(question: str) -> SearchPlan | None:
    clean = _URL_OR_EMAIL.sub(" ", question)
    if jurisdictions_in_question(clean) - {Jurisdiction.PUNJAB}:
        return None
    terms = tokens(clean)
    words = f" {' '.join(terms)} "
    sources = [key for key, aliases in _SOURCE_ALIASES.items() if any(_contains(words, alias) for alias in aliases)]
    source_id = sources[0] if len(sources) == 1 else None
    refs = set(_SECTION.findall(normalize_text(clean)))
    if len(refs) > 1 or any(nested for _, _, nested in refs):
        return None
    ref = next(iter(refs), None)
    if ref and not 0 < int(ref[0].rstrip("abcdefghijklmnopqrstuvwxyz")) <= 435:
        return None
    section = ref[0].upper() if ref else None
    subsection = (ref[1] or None) if ref and section else None
    named_years = {int(term) for term in terms if re.fullmatch(r"(?:19|20)[0-9]{2}", term)}
    if source_id in (_PAYMENT, _MINIMUM, CODE):
        named_years.discard({_PAYMENT: 1936, _MINIMUM: 2019, CODE: 2026}[source_id])
    if len(named_years) > 1:
        return None
    year = next(iter(named_years)) if len(named_years) == 1 else None
    matches = [
        (len(tokens(alias)), -index, topic)
        for index, topic in enumerate(_TOPICS)
        for alias in topic.aliases
        if _contains(words, alias)
    ]
    topic = max(matches, key=lambda match: match[:2])[2] if matches else None
    legal_terms = (_LOCAL_TERMS.get(term, term) for term in terms)
    focus = tuple(dict.fromkeys(term for term in legal_terms if term in _FOCUS))[:12]
    if topic is None and not section and not focus:
        return None
    query_parts = [topic.terms if topic else " ".join(focus)]
    if source_id:
        query_parts.append(_SOURCE_QUERY[source_id])
    if section:
        query_parts.insert(0, f"section {section}" + (f"({subsection})" if subsection else ""))
    if year and not (source_id == NOTICE and year == 2025):
        query_parts.append(str(year))
    targets = topic.targets if topic else ()
    if source_id and not any(target[0] == source_id for target in targets):
        targets = ()
    query = " ".join(part for part in query_parts if part)
    search_focus = frozenset(tokens(topic.terms) if topic else focus) & _FOCUS
    return SearchPlan(query, source_id, section, targets, search_focus, year, subsection)


def source_id_in_path(name: str, settings: LegalLibrarySettings) -> str | None:
    numeric_path = settings.store_path.replace(
        f"projects/{settings.project}/", f"projects/{settings.project_number}/", 1
    )
    stores = "|".join(re.escape(path) for path in (settings.store_path, numeric_path))
    match = re.fullmatch(rf"(?:{stores})/branches/(?:0|default_branch)/documents/([a-z0-9-]+)", name)
    return match[1] if match and match[1] in DOCUMENTS else None
