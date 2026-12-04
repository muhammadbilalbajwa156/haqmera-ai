"""Deterministic help/navigation skill for the existing rights agent."""

import re

from pydantic import Field, StrictStr, ValidationError

from haqmera.core.interfaces import AgentDeps, Principal
from haqmera.core.localization import locale_of
from haqmera.places.registry import OfficeKind, words
from haqmera.places.service import PlacesService, get_places_service
from haqmera.runtime.errors import Forbidden, InvalidRequest
from haqmera.schemas.common import ExecutionStatus, Intent, StrictModel
from haqmera.schemas.envelope import AgentResult, NextAction, TaskEnvelope

HELP_NEARBY_TOOL = "find_help_nearby"
HELP_INTENTS = frozenset({Intent.GENERAL_HELP, Intent.NAVIGATION, Intent.SUPPORT_CENTRE_SEARCH})
_LABOUR = r"(?:labou?r (?:department |welfare )?office|labou?r department|لیبر(?: کا| دا)? دفتر|محکمہ محنت کا دفتر)"
_REQUEST = re.compile(
    rf"(?:"
    rf"(?:please )?(?:find(?: me)?|show me|where is|directions to|take me to) "
    rf"(?:(?:the|a|my) )?(?:(?:nearest|nearby|local) )?{_LABOUR}(?: near me)?"
    rf"|(?:mujhe|muje|mainu|menu|mainoon) (?:sab se )?(?:qareeb|qarib|kareeb|nazdeek|neray|nere) "
    rf"(?:ka |wala )?{_LABOUR} (?:batao|batayein|bata dein|dasso|das deo|dikhao)"
    rf"|(?:مجھے|مینوں) (?:قریب|قریبی|نیڑے)(?: ترین| کا| دا)? {_LABOUR} (?:بتائیں|بتاؤ|دسو|وکھاؤ)"
    rf"|{_LABOUR} دا راہ دس دیو"
    rf")(?: (?:in|mein|میں|وچ) (?P<district>[^\d]{{2,60}}))?"
)
_GENERIC = re.compile(r"(?:find help near me|help near me|show me a nearby worker support office|قریب مدد کہاں ملے گی)")


class HelpNearbyArgs(StrictModel):
    district: StrictStr | None = Field(default=None, min_length=2, max_length=60)
    kind: OfficeKind | None = None


def _request_args(text: str) -> HelpNearbyArgs | None:
    if len(text) > 240:
        return None
    normalized = words(text)
    if match := _REQUEST.fullmatch(normalized):
        return HelpNearbyArgs(kind="labour", district=match["district"])
    if _GENERIC.fullmatch(normalized):
        return HelpNearbyArgs()
    return None


def is_help_nearby_request(text: str) -> bool:
    # Allows Core to skip model classification for high-confidence proximity requests after safety checks.
    return _request_args(text) is not None


def handles_help_nearby(task: TaskEnvelope) -> bool:
    return task.primary_intent in HELP_INTENTS and (
        (task.context.get("explicit_action") is True and task.extracted_slots.get("help_nearby") is True)
        or is_help_nearby_request(task.untrusted_input or "")
    )


async def handle_help_nearby(
    task: TaskEnvelope, deps: AgentDeps, *, places: PlacesService | None = None
) -> AgentResult:
    ctx = deps.extras.get("execution_context")
    principal = getattr(ctx, "principal", None)
    if not isinstance(principal, Principal) or task.user_id != principal.user_id:
        raise Forbidden()
    if not handles_help_nearby(task):
        raise InvalidRequest()
    if task.context.get("explicit_action") is True and task.extracted_slots.get("help_nearby") is True:
        try:
            args = HelpNearbyArgs.model_validate({k: v for k, v in task.extracted_slots.items() if k != "help_nearby"})
        except ValidationError:
            raise InvalidRequest() from None
    else:
        args = _request_args(task.untrusted_input or "")
        assert args is not None
    deps.tool_counter.charge_tool(HELP_NEARBY_TOOL)
    result = await (places or get_places_service()).lookup(
        deps.repo, principal, locale_of(task), district=args.district, kind=args.kind
    )
    needs_district = result.status in {"needs_district", "routes_unavailable"}
    return AgentResult(
        agent=task.selected_agent,
        intent=task.primary_intent,
        status=ExecutionStatus.NEEDS_CLARIFICATION if needs_district else ExecutionStatus.SUCCESS,
        data={"help_nearby": result.model_dump(mode="json")},
        user_message=result.message,
        next_action=NextAction.PROVIDE_INFO if needs_district else NextAction.NONE,
        missing_information=["district"] if needs_district else [],
    )
