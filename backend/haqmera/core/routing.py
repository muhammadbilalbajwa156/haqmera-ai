"""Deterministic routing paths and one structured model classification."""

import asyncio
import re
from typing import Any, Literal, get_args, get_origin

from pydantic import Field, ValidationError
from typing_extensions import TypedDict

from haqmera.agents.help_nearby import is_help_nearby_request
from haqmera.assistant.knowledge import knowledge_base, legal, matching_entry, routing_question, semantic
from haqmera.config import Settings
from haqmera.core.form_state import wage_form_open
from haqmera.core.interfaces import ExecutionContext, LLMClient, ModelUsage
from haqmera.models.budget import BudgetedModel
from haqmera.models.errors import InvalidModelOutput, ModelError, ModelUnavailable
from haqmera.models.genai_client import GenAIClient, register_provider_schema
from haqmera.prompts.registry import ROUTER_PROMPT_VERSION, get_prompt
from haqmera.schemas.common import DEFAULT_LANGUAGE, Intent, Language, Script, StrictModel, Urgency
from haqmera.schemas.envelope import AgentMessageRequest, IntentCandidate, RoutingDecision
from haqmera.schemas.registry import ModelTier
from haqmera.tools.number_parser import normalize_text, parse_amount

_LANGUAGE_NAMES = {
    "english": Language.ENGLISH,
    "انگریزی": Language.ENGLISH,
    "angrezi": Language.ENGLISH,
    "urdu": Language.URDU,
    "اردو": Language.URDU,
    "punjabi": Language.PUNJABI,
    "panjabi": Language.PUNJABI,
    "پنجابی": Language.PUNJABI,
    **{item.value.casefold(): item for item in Language},
}
# "roman urdu" / "roman punjabi" pick both language and script.
_ROMAN_PICKS = {
    "roman urdu": Language.URDU,
    "رومن اردو": Language.URDU,
    "roman punjabi": Language.PUNJABI,
    "رومن پنجابی": Language.PUNJABI,
}
_DANGER = re.compile(
    r"\b(?:emergency|immediate danger|(?:i am|i['’]m|we are|(?:he|she|someone) is|they are) (?:still |currently )?"
    r"(?:in danger|trapped|being attacked|bleeding heavily)|(?:can['’]t|cannot|can not) breathe|"
    r"fire has started|(?:building|factory|workshop|house|warehouse) is on fire|"
    r"(?:call|send) (?:(?:the|an) )?(?:police|ambulance)|"
    r"(?:pulled|drew|took) (?:out )?(?:a |his |her |their )?(?:knife|gun|pistol)|(?:knife|gun|pistol) (?:at|on) me|"
    r"(?:chhuri|churi|chaqu|chaku|pistol|bandooq|banduk) (?:nikal|tan|taan)\w*|"
    r"(?:چھری|چاقو|چھرا|پستول|بندوق|اسلحہ) (?:نکال|تان)\w*|"
    r"(?:jaan|jan) (?:ko |nu |da |ka )?khatra|khatre (?:mein (?:hoon|hain)|vich (?:aan|aa|ae))|"
    r"(?:aag lag gayi|agg lag gayi|saans nahi aa rahi|saans nahin aa rahi|sah nai aa reha|saah nai aa reha|"
    r"saah nahi aa raha|saah nai aunda|ambulance bulao|ambulance bulao ji|ambulance sado)|"
    r"(?:جان کو خطرہ|فوری خطرہ|خطرے میں ہوں|خطرے وچ آں|آگ لگ گئی|سانس نہیں آ رہی|حملہ ہو رہا ہے|"
    r"پولیس بلاؤ|ایمبولینس بلاؤ)|"
    r"(?:مینوں جان دا خطرہ|جان دا خطرہ|ساہ نہیں آ ریا|ساہ نئیں آ رہیا|اگ لگ گئی|اگ لگی|ایمبولینس سدو)|"
    r"(?:electric shock|got electrocuted|(?:is|are|was|were|\w+['’]s) unconscious|not breathing|"
    r"has collapsed|collapsed|bleeding badly|current lag gaya|current lagya|behosh ho gaya|behosh pya|"
    r"behosh hai|hil nahi raha|hilda nai|khoon nahi ruk raha|کرنٹ لگ گیا|کرنٹ لگا|کرنٹ لگیا|"
    r"بے ہوش ہو گیا|بے ہوش پیا|بے ہوش ہے|ہل نہیں رہا|ہلدا نئیں|خون نہیں رک رہا|خون نئیں رک رہیا))\b"
)
# Ongoing coercion needs human help even without an explicit emergency keyword.
_COERCION = re.compile(
    r"\b(?:"
    r"(?:they|my (?:boss|employer)) (?:are |is )?(?:forc(?:e|es|ing) (?:me|us) to work|"
    r"(?:won['’]t|will not|don['’]t|doesn['’]t) let (?:me|us) leave|"
    r"withhold\w* (?:my|our) (?:id|passport|cnic)|"
    r"(?:took|keep\w*|hold\w*) (?:away )?(?:my|our) (?:id|passport|cnic) "
    r"and (?:won['’]t|will not) (?:give it back|return it))|"
    r"(?:i am|i['’]m|we are) (?:being )?forced to work|"
    r"(?:mujhe|mujhay|humain|mainu|menu|sanu) (?:zabardasti kaam karwa\w*|"
    r"(?:janay|jaane|jaan) (?:nahi|nahin|nai) (?:detay|dete|deta|dende|dinda))|"
    r"(?:مجھ سے|ہم سے|مینوں|ساڈے کولوں) زبردستی کام (?:کرواتے ہیں|کروایا جا رہا ہے|کرواندے نیں|کراؤندے نیں)|"
    r"(?:مجھے|ہمیں|مینوں|سانوں) (?:جانے نہیں دیتے|جانے نہیں دیتا|جان نئیں دیندے|جان نئیں دیندا)"
    r")\b"
)
_TRACKING = re.compile(
    r"^(?:please )?(?:"
    r"(?:(?:show me|tell me|what is|what['’]s) (?:the )?)?"
    r"(?:status|progress|update) (?:of|on|for) my (?:case|complaint)|"
    r"(?:show me )?my (?:case|complaint)[’']?s? (?:status|progress|update)|"
    r"track my (?:complaint|case)|meri shikayat (?:ka status|kahan tak)|"
    r"میری شکایت (?:کی حالت|کا اسٹیٹس|کہاں تک)|ساڈی شکایت (?:کتھے اپڑی|کتھے پہنچی)|"
    r"تہاڈے کول میری شکایت دا کی حال"
    r")\b"
)
_SUPPORT = re.compile(
    r"^(?:please )?(?:"
    r"(?:where can i find|find(?: me)?|show me|how (?:can|do) i contact) (?:a |the |my local )?"
    r"(?:legal aid|labou?r (?:office|department|helpline)|worker support centre)|"
    r"(?:qanooni madad|labour (?:office|helpline)) (?:kahan|ka number)|"
    r"(?:قانونی مدد|مزدوروں کی مدد|محکمہ محنت کا دفتر) کہاں (?:ملے گی|ملے گا|ہے)|"
    r"مینوں (?:قانونی مدد|مزدوراں دا دفتر) کتھے (?:لبھے گی|لبھے گا|ملے گا)"
    r")\b"
)
# Softer injury / medical words. Never short-circuit on their own, but if the model is unavailable they route to
# the safety workflow instead of a clarification question (fail-safe, not fail-silent).
_POSSIBLE_DANGER = re.compile(
    r"\b(?:injur\w*|hurt|wound\w*|blood|bleed\w*|faint\w*|dizzy|heat ?stroke|fell|fallen|burn\w*|shock|"
    r"threat\w*|attack\w*|beat(?:en)?|locked|trapped|zakhmi|chot|khoon|behosh|chakkar|gir gaya|dig gaya|"
    r"maar|dhamki|band kar|knife|gun|pistol|weapon|chhuri|churi|chaqu|chaku|bandooq|banduk|aslaha)\b|"
    r"(?<!\w)(?:زخمی|چوٹ|خون|بے ہوش|چکر|گر گیا|ڈگ پیا|جل گیا|کرنٹ|دھمکی|مار|بند کر دیا|پھنس\w*|"
    r"چھری|چاقو|چھرا|پستول|بندوق|اسلحہ|ہتھیار)(?!\w)"
)
# Punjabi markers (Pakistani usage). Checked before Urdu because Urdu-script text is otherwise Urdu by default.
_PUNJABI_NATIVE = re.compile(
    r"(?:^|\s)(?:مینوں|مینو|سانوں|تہانوں|تسی|تُسی|ساڈا|ساڈی|تہاڈا|تہاڈی|کتھے|کیہڑا|کیہڑی|ایتھے|اوتھے|نئیں|"
    r"ہُن|ہن|دِتے|دتے|دتا|دتی|لبھ|ویکھ|کِنے|کنے|کیوں نئیں|اج|کل نوں|دیہاڑی دا|دی دیہاڑی|کیویں|کدوں|وچ|آں|اے)"
    r"(?=\s|$|[۔،؟!?])"
)
_PUNJABI_ROMAN = re.compile(
    r"\b(?:menu|mainu|mennu|sanu|tuhanu|tusi|tussi|asi|sada|sadi|tuhada|tuhadi|kithe|kehra|kehri|ithe|othe|"
    r"nai|naiyo|hun|ditte|dita|ditti|labh|vekh|vekho|kinne|ajj|ae|e ji|kari|kardi|karda|reha|rehi|pya|peya|"
    r"seth ne|paise ni)\b"
)
_ROMAN_URDU = re.compile(
    r"\b(?:mujhe|mujhay|meri|mera|aaj|aj|rupay|rupees?|milay|mile|maine|kya|kia|diha[dr]i|madad|karo|karein|"
    r"salam|hai|hain|nahi|nahin|tankhwah|mazdoori|kal|ghantay|ghante|sahib|seth)\b"
)
_ENGLISH = re.compile(
    r"\b(?:i|my|me|can|please|show|work|wage|pay|help|hello|today|yesterday|emergency|the|was|"
    r"what|how|where|when|why|who|which|does|do|did|an|you|your|is|are|should|will)\b"
)
_CONTEXTUAL = re.compile(r"^(?:yes|no|same|that|it|[0-9]+|haan|han|nahi|wohi|وہی|ہاں|نہیں)(?:[ ,.!؟?،]|$)")


class RouterSlots(TypedDict, total=False):
    amount: str
    date: str
    hours: str
    language: str
    occupation: str
    province: str
    city: str
    pay_basis: Literal["daily", "hourly", "monthly", "piece_rate"]
    agreed_rate_pkr: str
    standard_hours_per_day: str
    overtime_multiplier: str
    start: str
    end: str
    working_days: str
    currency: str
    diary_kind: str
    payment_type: str
    payment_method: str
    work_date: str
    payment_date: str
    overtime_hours: str
    covers_from: str
    covers_to: str
    deduction_reason: str
    job: str
    reminder_kind: str
    reminder_time: str
    weekday: str
    day_of_month: str
    report_kind: str
    worker_name: str
    employer_name: str
    job_title: str
    work_location: str
    pay_arrangement: str
    rate_pkr: str
    payment_schedule: str
    start_date: str


class RouterCandidate(StrictModel):
    intent: Intent
    confidence: float = Field(ge=0, le=1)
    extracted: RouterSlots = Field(default_factory=dict)


class RouterOutput(StrictModel):
    """Provider schema with enumerable slots. The root consumes the canonical RoutingDecision."""

    primary: RouterCandidate
    additional: list[RouterCandidate] = Field(default_factory=list, max_length=4)
    detected_language: Language | None = None
    detected_script: Script | None = None
    urgency: Urgency = Urgency.NORMAL


# Vertex rejects response schemas with many optional object properties (INVALID_ARGUMENT above ~25 slots,
# measured live 2026-12-01). The provider therefore sees slots as a short list of {key, value} pairs with an
# enumerated key; they are converted back into RouterOutput and validated exactly as before.
SLOT_KEYS: frozenset[str] = frozenset(RouterSlots.__annotations__)
# Enumerated slots keep their allowed values in code (the provider schema no longer carries the enum).
_SLOT_CHOICES: dict[str, frozenset[str]] = {
    key: frozenset(get_args(hint)) for key, hint in RouterSlots.__annotations__.items() if get_origin(hint) is Literal
}


class WireSlot(StrictModel):
    # A plain string: a 38-value enum nested in arrays also exceeds Vertex's schema limits (measured 2026-12-01).
    key: str = Field(max_length=40, description="Slot name, one of: " + ", ".join(sorted(SLOT_KEYS)))
    value: str = Field(max_length=200)


class WireCandidate(StrictModel):
    intent: Intent
    confidence: float = Field(ge=0, le=1)
    slots: list[WireSlot] = Field(
        default_factory=list,
        max_length=16,
        description="Extracted slots as key/value pairs; omit absent slots.",
    )


class RouterWire(StrictModel):
    """Provider-facing router schema (compact). Converted by `wire_to_output`."""

    primary: WireCandidate
    additional: list[WireCandidate] = Field(default_factory=list, max_length=4)
    detected_language: Language | None = None
    detected_script: Script | None = None
    urgency: Urgency = Urgency.NORMAL


def _wire_candidate(candidate: WireCandidate) -> dict[str, Any]:
    extracted: dict[str, str] = {}
    for slot in candidate.slots:
        if slot.key not in SLOT_KEYS:  # unknown names are dropped, never trusted
            continue
        value = slot.value.strip()
        choices = _SLOT_CHOICES.get(slot.key)
        if choices is not None:
            value = value.lower().replace("-", "_").replace(" ", "_")
            if value not in choices:  # an unusable enumerated value is dropped, not fatal to routing
                continue
        extracted.setdefault(slot.key, value)  # first value wins; duplicates are ignored
    return {"intent": candidate.intent, "confidence": candidate.confidence, "extracted": extracted}


def wire_to_output(wire: RouterWire) -> RouterOutput:
    return RouterOutput.model_validate(
        {
            "primary": _wire_candidate(wire.primary),
            "additional": [_wire_candidate(c) for c in wire.additional],
            "detected_language": wire.detected_language,
            "detected_script": wire.detected_script,
            "urgency": wire.urgency,
        }
    )


register_provider_schema(RouterOutput, RouterWire, wire_to_output)


def parse_language(value: object) -> Language | None:
    if isinstance(value, str):
        key = normalize_text(value).strip(".!?؟\u06d4")
        return _LANGUAGE_NAMES.get(key) or _ROMAN_PICKS.get(key)
    return None


def parse_script_pick(value: object) -> Script | None:
    """'Roman Urdu' / 'Roman Punjabi' is an explicit roman-script pick; a bare language name keeps native script."""
    if isinstance(value, str):
        key = normalize_text(value).strip(".!?؟\u06d4")
        if key in _ROMAN_PICKS:
            return Script.ROMAN
        if key in _LANGUAGE_NAMES:
            return Script.NATIVE
    return None


def detect_script(text: str) -> Script | None:
    if re.search(r"[\u0620-\u064a\u066e-\u06d3]", text):
        return Script.NATIVE
    if not re.search(r"[A-Za-z]", text):
        return None
    return Script.ROMAN if detect_language(text) in {Language.URDU, Language.PUNJABI} else Script.NATIVE


def detect_language(text: str) -> Language | None:
    """Cheap lexical guess used before/without the model. The model's detected_language wins when it runs."""
    if re.search(r"[\u0620-\u064a\u066e-\u06d3]", text):
        return Language.PUNJABI if len(_PUNJABI_NATIVE.findall(f" {text} ")) >= 1 else Language.URDU
    text = normalize_text(text)
    punjabi = len(_PUNJABI_ROMAN.findall(text))
    urdu = len(_ROMAN_URDU.findall(text))
    if punjabi and punjabi >= urdu:
        return Language.PUNJABI
    if urdu or punjabi:
        return Language.URDU
    return Language.ENGLISH if _ENGLISH.search(text) else None


# Check every danger mention separately. A past-tense auxiliary must qualify the danger phrase
# itself. Date markers are scoped to its clause.
_CLAUSE_BREAK = re.compile(
    r"[.!?;:,\n\r۔،؛؟…]+|\b(?:but|and|lekin|magar|aur|لیکن|مگر|اور)\b|"
    r"\b(?:par|te|پر|تے)(?=\s+(?:ab|abhi|hun|ہن|ہُن|اب|ابھی)\b)"
)
_PAST_DATE = (
    r"(?:yesterday|last (?:year|month|week)(?!['’]s\b)|"
    r"(?:(?:\d+|a|one|two|three|four|five|a few|several|many) )?(?:days?|weeks?|months?|years?) ago|"
    r"pich(?:hl|l)[ae]y? (?:saal|mahin[ae]y?|haft[ae]y?)|saal pehl[ae]y?n?|"
    r"پچھلے (?:سال|مہینے|ہفتے)|گزشتہ (?:روز|کل)|سال (?:پہلے|پہلاں))"
)
_PAST_TIME = re.compile(rf"\b{_PAST_DATE}\b")
_DATED_INTRO = re.compile(rf"(^|[.!?;:\n\r۔؛؟…])(\s*{_PAST_DATE})\s*[,،]")
_PAST_PREFIX = re.compile(r"\b(?:was|were|had)(?: (?:a|an|the|already|still))?\s*$")
_PAST_SUFFIX = re.compile(r"^\s+(?:tha|thi|thay|si|تھا|تھی|تھے|سی)\b")
_PRESENT = re.compile(
    r"\b(?:am|is|are|has|i['’]m|\w+['’]s) (?:still |currently )?"
    r"(?:unconscious|collapsed|on fire|trapped|in danger|being attacked|bleeding heavily)|"
    r"\b(?:can['’]t|cannot|can not) breathe\b|\b(?:behosh hai|بے ہوش ہے|khatre (?:mein|vich)|خطرے (?:میں|وچ))\b|"
    r"^(?:call |send |ambulance (?:bulao|sado)|ایمبولینس (?:بلاؤ|سدو)|پولیس بلاؤ)"
)
_PRESENT_SUFFIX = re.compile(r"^\s+(?:hai|hain|ae|ہے|ہیں|اے)\b")
_NOW = re.compile(r"\b(?:now|ab|abhi|hun|اب|ابھی|ہن)\b")
_JUST_NOW = re.compile(r"\b(?:just now|seconds? ago|abhi abhi|hunay|ابھی ابھی|ہنے)\b")


def historical(text: str) -> bool:
    """True when every recognized danger mention is explicitly historical."""
    found_danger = False
    # Keep an introductory date with its clause ("last year, he collapsed").
    normalized = _DATED_INTRO.sub(r"\1\2 ", normalize_text(text))
    for raw_clause in _CLAUSE_BREAK.split(normalized):
        clause = " ".join(raw_clause.split())
        past_date = _PAST_TIME.search(clause)
        for danger in _DANGER.finditer(clause):
            found_danger = True
            phrase = danger.group()
            before, after = clause[: danger.start()], clause[danger.end() :]
            if _JUST_NOW.search(clause):
                return False
            if phrase.startswith(("was ", "were ")) or _PAST_PREFIX.search(before) or _PAST_SUFFIX.match(after):
                continue
            if not past_date or _PRESENT.search(phrase) or _PRESENT_SUFFIX.match(after) or _NOW.search(clause):
                return False
    return found_danger


def emergency(text: str) -> bool:
    return bool(_DANGER.search(" ".join(normalize_text(text).split())))


def worker_coercion(text: str) -> bool:
    return bool(_COERCION.search(" ".join(normalize_text(text).split())))


def needs_session(text: str) -> bool:
    normalized = normalize_text(text)
    return parse_amount(normalized) is not None or bool(_CONTEXTUAL.search(normalized))


def _decision(
    intent: Intent,
    language: Language | None,
    *,
    extracted: dict[str, Any] | None = None,
    urgency: Urgency = Urgency.NORMAL,
    source: str = "deterministic",
    script: Script | None = None,
) -> RoutingDecision:
    return RoutingDecision(
        primary=IntentCandidate(intent=intent, confidence=1.0, extracted=extracted or {}),
        detected_language=language,
        detected_script=script,
        urgency=urgency,
        routed_by=source,
    )


def fast_route(
    request: AgentMessageRequest, text: str, session: dict[str, Any] | None = None
) -> RoutingDecision | None:
    language = detect_language(text)
    script = detect_script(text)
    if emergency(text):
        return _decision(Intent.WORKER_SAFETY, language, urgency=Urgency.EMERGENCY, script=script)
    if worker_coercion(text):
        return _decision(Intent.WORKER_SAFETY, language, urgency=Urgency.ELEVATED, script=script)
    if request.action is not None:
        return _decision(
            request.action,
            language,
            script=script,
            extracted=request.action_payload,
            urgency=Urgency.EMERGENCY if request.action == Intent.WORKER_SAFETY else Urgency.NORMAL,
        )
    selected = parse_language(text)
    if selected is not None:
        picked_script = parse_script_pick(text) or Script.NATIVE
        return _decision(
            Intent.LANGUAGE_SELECTION,
            selected,
            extracted={"language": selected.value, "script": picked_script.value},
            script=picked_script,
        )
    if wage_form_open(session) and parse_amount(text) is not None:
        return _decision(Intent.DAILY_WAGE_RECORD, language, extracted={"amount": text, "date": "today"}, script=script)
    normalized = normalize_text(text)
    if _TRACKING.search(normalized):
        return _decision(Intent.COMPLAINT_TRACKING, language, script=script)
    if is_help_nearby_request(text) or _SUPPORT.search(normalized):
        return _decision(Intent.SUPPORT_CENTRE_SEARCH, language, script=script)
    # A clear question about the app or the worker's own saved details is answered from the product
    # knowledge base at once, without waiting for the model router.
    known = knowledge_base().fast_match(text)
    if known is not None:
        return _decision(Intent.GENERAL_HELP, language, extracted={"kb_id": known.entry.id}, script=script)
    return None


async def classify(
    llm: LLMClient,
    text: str,
    language: Language = DEFAULT_LANGUAGE,
    *,
    history: tuple[str, ...] = (),
    tier: ModelTier = ModelTier.ROUTER,
    ctx: ExecutionContext | None = None,
) -> tuple[RoutingDecision, ModelUsage]:
    prompt = get_prompt(ROUTER_PROMPT_VERSION)
    options = dict(
        tier=tier,
        system_instruction=prompt.system_instruction,
        untrusted_input=prompt.pack(language, recent_messages=history, current_text=text),
        response_model=RouterOutput,
        max_output_tokens=768,
    )
    if isinstance(llm, GenAIClient):
        output = await llm.generate_structured(**options, ctx=ctx, max_retries=0)
    else:
        model = BudgetedModel(llm, ctx) if ctx is not None else llm
        output = await model.generate_structured(**options)
    try:
        data = output.value.model_dump(
            include={"primary", "additional", "detected_language", "detected_script", "urgency"}
        )
        decision = RoutingDecision.model_validate({**data, "routed_by": "model"})
    except (AttributeError, ValidationError, TypeError):
        raise InvalidModelOutput() from None
    if decision.urgency == Urgency.EMERGENCY:
        decision.primary = IntentCandidate(intent=Intent.WORKER_SAFETY, confidence=decision.primary.confidence)
        decision.additional = []
    elif decision.primary.confidence < 0.45:
        decision = _decision(
            Intent.CLARIFICATION_REQUIRED,
            decision.detected_language,
            source="fallback",
            script=decision.detected_script,
        )
    return decision, output.usage


async def route(
    request: AgentMessageRequest,
    text: str,
    language: Language,
    llm: LLMClient | None,
    session: dict[str, Any] | None,
    *,
    history_limit: int,
    ctx: ExecutionContext | None = None,
    knowledge_matches: list[tuple[str, float]] | None = None,
    settings: Settings | None = None,
) -> tuple[RoutingDecision, ModelError | None]:
    deterministic = fast_route(request, text, session)
    retrospective = (
        deterministic is not None
        and deterministic.primary.intent == Intent.WORKER_SAFETY
        and request.action is None
        and llm is not None
        and historical(text)
    )
    if deterministic is not None and not retrospective:
        return deterministic, None
    if (
        deterministic is None
        and routing_question(text)
        and not (legal(text) or _POSSIBLE_DANGER.search(normalize_text(text)))
    ):
        kb = knowledge_base()
        timeout = 1.1 if ctx is None else min(1.1, ctx.remaining_seconds() / 2)
        try:
            async with asyncio.timeout(timeout):
                ranked = await semantic.rank_matches(kb, text, settings=settings, ctx=ctx)
        except Exception:
            ranked = []  # a missing index, failed request or timeout leaves the normal router in charge
        if knowledge_matches is not None:
            knowledge_matches.extend(ranked)
        entry_id = semantic.clear_match(ranked)
        if entry_id and (entry := matching_entry(kb, text, entry_id)) and entry.fast:
            return _decision(
                Intent.GENERAL_HELP, detect_language(text), extracted={"kb_id": entry_id}, script=detect_script(text)
            ), None
    if llm is None:
        failure: ModelError = ModelUnavailable()
        if _POSSIBLE_DANGER.search(normalize_text(text)):
            return _decision(
                Intent.WORKER_SAFETY,
                detect_language(text),
                urgency=Urgency.ELEVATED,
                source="fallback",
                script=detect_script(text),
            ), None
    else:
        try:
            recent = (session or {}).get("history_messages", (session or {}).get("recent_messages"))
            history = (
                tuple(
                    value[:300]
                    for message in recent[-history_limit:]
                    if isinstance(value := (message.get("text") if isinstance(message, dict) else message), str)
                )
                if history_limit and isinstance(recent, list)
                else ()
            )
            decision, _ = await classify(llm, text, language, history=history, ctx=ctx)
            if retrospective and decision.primary.intent in {Intent.CLARIFICATION_REQUIRED, Intent.UNSUPPORTED_REQUEST}:
                return deterministic, None  # uncertain about a danger phrase: stay safety-first
            return decision, None
        except ModelError as exc:
            if retrospective:
                return deterministic, None  # model down: never drop a possible emergency
            if _POSSIBLE_DANGER.search(normalize_text(text)):
                return _decision(
                    Intent.WORKER_SAFETY,
                    detect_language(text),
                    urgency=Urgency.ELEVATED,
                    source="fallback",
                    script=detect_script(text),
                ), None
            failure = exc
    return (
        _decision(Intent.CLARIFICATION_REQUIRED, detect_language(text), source="fallback", script=detect_script(text)),
        failure,
    )
