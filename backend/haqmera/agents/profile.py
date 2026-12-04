"""Validate profile proposals against the worker's current request."""

from typing import Any
from uuid import uuid4

from pydantic import ValidationError

from haqmera.agents.adk import ADKSpecialist
from haqmera.core.interfaces import AgentDeps
from haqmera.core.localization import Locale, language_name, locale_of, tr
from haqmera.core.routing import parse_language, parse_script_pick
from haqmera.schemas.common import ExecutionStatus, Intent, Language, Script
from haqmera.schemas.domain import EmploymentInfo, ProfilePatch, UIPreferences
from haqmera.schemas.envelope import AgentResult, NextAction, ProposedStateChange, StateChangeKind, TaskEnvelope
from haqmera.tools.number_parser import grounded_span, parse_number

_EMPLOYMENT = frozenset(EmploymentInfo.model_fields)
_NUMERIC = frozenset({"agreed_rate_pkr", "standard_hours_per_day", "overtime_multiplier"})
_BASIS_PHRASES = {
    "daily": ("daily", "per day", "roz", "روزانہ", "دیہاڑی", "dihari"),
    "hourly": ("hourly", "per hour", "fi ghanta", "فی گھنٹہ"),
    "monthly": ("monthly", "per month", "mahina", "ماہانہ", "مہینہ"),
    "piece_rate": ("piece rate", "piece-rate", "per piece", "fi piece", "فی پیس"),
}
_LANGUAGE_ALIASES = {
    Language.URDU: ("urdu", "اردو", "roman urdu", "رومن اردو"),
    Language.ENGLISH: ("english", "angrezi", "انگریزی"),
    Language.PUNJABI: ("punjabi", "panjabi", "پنجابی", "roman punjabi", "رومن پنجابی"),
}


def _script(task: TaskEnvelope, selected: Language) -> Script:
    """Explicit script slot > 'Roman Urdu/Punjabi' wording > the script the worker is typing in."""
    slots = task.extracted_slots
    for value in (slots.get("script"), slots.get("preferred_script")):
        if value in {item.value for item in Script}:
            return Script(value)
    picked = parse_script_pick(slots.get("language", task.untrusted_input))
    if picked is Script.ROMAN:
        return picked
    if selected == Language.ENGLISH:
        return Script.NATIVE
    return task.detected_script or Script.NATIVE


def _language(task: TaskEnvelope) -> Language | None:
    slots = task.extracted_slots
    value = slots.get("language", slots.get("preferred_language", task.untrusted_input))
    language = parse_language(value)
    if language is None or task.context.get("explicit_action"):
        return language
    return (
        language if any(grounded_span(alias, task.untrusted_input) for alias in _LANGUAGE_ALIASES[language]) else None
    )


def _profile_patch(task: TaskEnvelope) -> ProfilePatch:
    slots = task.extracted_slots
    explicit = bool(task.context.get("explicit_action"))
    payload = slots.get("patch", slots) if explicit else slots
    if not isinstance(payload, dict):
        return ProfilePatch()
    fields: dict[str, Any] = {}
    employment = payload.get("employment", payload)
    if isinstance(employment, dict):
        values = {}
        for key in employment.keys() & _EMPLOYMENT:
            value = employment[key]
            if not explicit:
                if key == "pay_basis":
                    if not isinstance(value, str) or not any(
                        grounded_span(phrase, task.untrusted_input) for phrase in _BASIS_PHRASES.get(value, ())
                    ):
                        continue
                elif not grounded_span(value, task.untrusted_input):
                    continue
            values[key] = parse_number(value) if key in _NUMERIC and value is not None else value
            if key in _NUMERIC and value is not None and values[key] is None:
                raise ValueError("Invalid contract number")
        if values:
            fields["employment"] = values
    if explicit:
        for field in ("display_name", "onboarding_completed", "preferred_language"):
            if field in payload:
                fields[field] = payload[field]
        if "ui" in payload and isinstance(payload["ui"], dict):
            ui = {key: value for key, value in payload["ui"].items() if key in UIPreferences.model_fields}
            if ui:
                fields["ui"] = ui
    return ProfilePatch.model_validate(fields)


class ProfileAgent(ADKSpecialist):
    async def execute(self, task: TaskEnvelope, deps: AgentDeps) -> AgentResult:
        language = locale_of(task)
        base = {"agent": self.name, "intent": task.primary_intent}
        explicit = bool(task.context.get("explicit_action"))
        if task.primary_intent == Intent.LANGUAGE_SELECTION:
            selected = _language(task)
            if selected is None:
                return AgentResult(
                    **base,
                    status=ExecutionStatus.NEEDS_CLARIFICATION,
                    user_message=tr(language, "language_pick"),
                    next_action=NextAction.PROVIDE_INFO,
                    missing_information=["language"],
                )
            script = _script(task, selected)
            target = Locale(selected, script)
            summary = tr(target, "language_confirm", language=language_name(target, selected))
            change = ProposedStateChange(
                change_id=uuid4().hex,
                kind=StateChangeKind.LANGUAGE_SET,
                payload={"preferred_language": selected.value, "preferred_script": target.script.value},
                summary_for_user=summary,
                requires_confirmation=not explicit,
            )
        else:
            if explicit and task.extracted_slots.get("operation") == "read":
                return AgentResult(
                    **base,
                    status=ExecutionStatus.SUCCESS,
                    user_message=tr(language, "profile_show"),
                    data={"profile": task.context.get("profile")},
                )
            try:
                patch = _profile_patch(task)
            except (ValidationError, ValueError):
                patch = ProfilePatch()
            if not patch.model_fields_set:
                message = "onboarding" if task.primary_intent == Intent.ONBOARDING else "profile_invalid"
                return AgentResult(
                    **base,
                    status=ExecutionStatus.NEEDS_CLARIFICATION,
                    user_message=tr(language, message),
                    next_action=NextAction.PROVIDE_INFO,
                )
            summary = (
                tr(language, "profile_confirm_name", name=patch.display_name)
                if patch.display_name
                else tr(language, "profile_confirm")
            )
            profile = task.context.get("profile") or {}
            payload = patch.model_dump(mode="json", exclude_unset=True)
            # Preserve fields for repositories that replace nested objects when applying a patch.
            for key in ("employment", "ui"):
                if key in payload:
                    payload[key] = {**profile.get(key, {}), **payload[key]}
            change = ProposedStateChange(
                change_id=f"{profile.get('version', 0)}-{uuid4().hex}",
                kind=StateChangeKind.PROFILE_UPDATE,
                payload=payload,
                summary_for_user=summary,
            )

        data: dict[str, Any] = {"changes": change.payload}
        if change.kind == StateChangeKind.LANGUAGE_SET:
            requested = Locale(
                Language(change.payload["preferred_language"]), Script(change.payload["preferred_script"])
            )
            data["ui_preferences"] = {
                "language": requested.language.value,
                "script": requested.script.value,
                "direction": requested.direction,
            }
        return AgentResult(
            **base,
            status=ExecutionStatus.NEEDS_CONFIRMATION if change.requires_confirmation else ExecutionStatus.SUCCESS,
            user_message=summary,
            data=data,
            proposed_changes=[change],
            next_action=NextAction.CONFIRM if change.requires_confirmation else NextAction.NONE,
        )
