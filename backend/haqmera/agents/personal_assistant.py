"""Personal Assistant Agent — the worker-facing runtime agent (Phase 2).

One ADK agent with a closed set of validated skills. It never touches storage directly: reads come through the
task context / AgentDeps, and every change is a ProposedStateChange that HaqMeraCore validates, confirms and
applies through the StateChangeApplier.

Skills (deterministic unless noted):
- profile & language   (ProfileSkill)            — language/script, UI prefs, employment details
- wages                (WageSkill, model-assisted) — record (confirm-first), history, wage/overtime analysis
- safety               (deterministic)           — emergency guidance 15 / 1122, CONTACT_HUMAN
- onboarding / tour / help (deterministic)       — point the app at the onboarding and tour workflows
"""

from __future__ import annotations

import asyncio
import re

from haqmera.agents.adk import ADKSpecialist
from haqmera.agents.diary import DIARY_INTENTS, run_diary_skill, uses_diary
from haqmera.agents.help_nearby import handle_help_nearby, handles_help_nearby
from haqmera.agents.profile import ProfileAgent as ProfileSkill
from haqmera.agents.wage import WageAgent as WageSkill
from haqmera.assistant.knowledge import is_question, knowledge_base, legal, matching_entry, render_answer, unknown_reply
from haqmera.assistant.knowledge.personal_answers import read_answer
from haqmera.assistant.knowledge.semantic import smart_pick
from haqmera.core.interfaces import AgentDeps
from haqmera.core.localization import locale_of, tr
from haqmera.schemas.common import ExecutionStatus, Intent
from haqmera.schemas.envelope import AgentResult, NextAction, TaskEnvelope

PROFILE_INTENTS = frozenset({Intent.LANGUAGE_SELECTION, Intent.PROFILE_UPDATE})
WAGE_INTENTS = frozenset(
    {
        Intent.DAILY_WAGE_RECORD,
        Intent.WAGE_HISTORY,
        Intent.WAGE_ANALYSIS,
        Intent.OVERTIME_ANALYSIS,
    }
)
PERSONAL_ASSISTANT_INTENTS = [
    *sorted(PROFILE_INTENTS),
    Intent.ONBOARDING,
    Intent.APP_TOUR,
    Intent.GENERAL_HELP,
    Intent.WORKER_SAFETY,
    *sorted(WAGE_INTENTS | DIARY_INTENTS),
]


class PersonalAssistantAgent(ADKSpecialist):
    def _skill(self, kind: type[ADKSpecialist]) -> ADKSpecialist:
        # Skills share this agent's name and registration, so results stay attributed to the assistant.
        return kind(name=self.name, description=self.description, registration=self.registration)

    async def execute(self, task: TaskEnvelope, deps: AgentDeps) -> AgentResult:
        intent = task.primary_intent
        locale = locale_of(task)
        if intent == Intent.WORKER_SAFETY:
            return AgentResult(
                status=ExecutionStatus.SUCCESS,
                agent=self.name,
                intent=intent,
                user_message=tr(locale, "emergency"),
                data={"emergency_numbers": {"police": "15", "rescue": "1122"}},
                next_action=NextAction.CONTACT_HUMAN,
            )
        if intent in PROFILE_INTENTS:
            return await self._skill(ProfileSkill).execute(task, deps)
        if uses_diary(intent, task.extracted_slots, task.untrusted_input):
            return await run_diary_skill(task, deps)
        if intent in WAGE_INTENTS:
            return await self._skill(WageSkill).execute(task, deps)
        if intent == Intent.ONBOARDING:
            return AgentResult(
                status=ExecutionStatus.SUCCESS,
                agent=self.name,
                intent=intent,
                user_message=tr(locale, "onboarding_open"),
                data={"action": "open_onboarding"},
                next_action=NextAction.PROVIDE_INFO,
            )
        if intent == Intent.APP_TOUR:
            return AgentResult(
                status=ExecutionStatus.SUCCESS,
                agent=self.name,
                intent=intent,
                user_message=tr(locale, "tour_open"),
                data={"action": "open_tour"},
            )
        if handles_help_nearby(task):
            return await handle_help_nearby(task, deps)
        # Match the original question and render the catalogue answer in the active language.
        known = await _from_knowledge(task, deps, locale.language.value)
        if known is not None:
            return known
        return AgentResult(  # GENERAL_HELP
            status=ExecutionStatus.SUCCESS,
            agent=self.name,
            intent=intent,
            user_message=f"{_returned_greeting(task.untrusted_input, locale.key)}{tr(locale, 'help')}",
            data={"actions": ["record_wage", "wage_history", "open_tour", "open_settings"]},
        )


async def _from_knowledge(task: TaskEnvelope, deps: AgentDeps, locale_key: str) -> AgentResult | None:
    """Answer from the product knowledge base and the worker's own saved details; never from guesswork."""
    text = (task.untrusted_input or "").strip()
    if not text:
        return None
    kb = knowledge_base()
    entry_id = task.extracted_slots.get("kb_id")
    entry = matching_entry(kb, text, entry_id)
    if entry is None and deps.llm is not None and task.budget.max_model_calls > 0 and not legal(text):
        try:
            picked = await asyncio.wait_for(
                smart_pick(deps.llm, kb, text, ranked=deps.extras.get("knowledge_matches")),
                timeout=_PICK_TIMEOUT_SECONDS,
            )
        except Exception:
            picked = None
        if picked is not None:
            entry = matching_entry(kb, text, picked)
    if entry is None:
        if not is_question(text) or _SALAAM.search(text) or _HELLO.search(text):
            return None  # greetings and short remarks keep the friendly help line
        return AgentResult(
            status=ExecutionStatus.SUCCESS,
            agent=_AGENT_NAME,
            intent=Intent.GENERAL_HELP,
            user_message=unknown_reply(locale_key),
            data={"knowledge": None, "actions": ["record_wage", "wage_history", "rights", "help_centres"]},
            next_action=NextAction.PROVIDE_INFO,
        )
    ctx = deps.extras.get("execution_context")
    found = (
        await read_answer(deps.repo, ctx, entry, locale_key, profile=deps.extras.get("knowledge_profile"))
        if ctx is not None
        else render_answer(entry, locale_key, task.context.get("profile"), task.context.get("job"))
    )
    return AgentResult(
        status=ExecutionStatus.SUCCESS,
        agent=_AGENT_NAME,
        intent=Intent.GENERAL_HELP,
        user_message=found.text,
        data={"knowledge": found.entry_id, "actions": [found.action] if found.action else []},
        next_action=NextAction.NONE if found.known else NextAction.PROVIDE_INFO,
    )


_AGENT_NAME = "PersonalAssistantAgent"
_PICK_TIMEOUT_SECONDS = 3.0

_SALAAM = re.compile(r"(?:السلام|اسلام|assalam|asalam|salaam|salam)", re.IGNORECASE)
_HELLO = re.compile(r"^\W*(?:hello|hi|hey)\b", re.IGNORECASE)
_SALAAM_REPLY = {
    "ur": "وعلیکم السلام! ",
    "ur-roman": "Wa alaikum assalam! ",
    "pa": "وعلیکم السلام! ",
    "en": "Wa alaikum assalam! ",
}


def _returned_greeting(text: str | None, locale_key: str) -> str:
    """Return a spoken salaam before the help line, as a person would; no other wording changes."""
    if not text or len(text) > 60:
        return ""
    if _SALAAM.search(text):
        return _SALAAM_REPLY[locale_key]
    return "Hello! " if locale_key == "en" and _HELLO.search(text) else ""
