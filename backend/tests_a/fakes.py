"""Protocol fakes for Intelligence tests."""

from datetime import date
from typing import Any
from uuid import uuid4

from pydantic import BaseModel

from haqmera.core.interfaces import ModelUsage, Principal, StructuredOutput
from haqmera.schemas.common import ErrorCode, ExecutionStatus, Intent, Language, Script, text_direction, utcnow
from haqmera.schemas.domain import ProfilePatch, WageEntry, WageEntryDraft, WorkerProfile
from haqmera.schemas.envelope import AgentResult, PendingConfirmation, ProposedStateChange, StateChangeKind


class FakeFailure(Exception):
    def __init__(self, error_code: ErrorCode) -> None:
        self.error_code = error_code


class FakeRepo:
    backend_name = "fake"

    def __init__(self) -> None:
        self.profiles: dict[str, WorkerProfile] = {}
        self.entries: dict[tuple[str, str], WageEntry] = {}
        self.pending: dict[tuple[str, str], PendingConfirmation] = {}
        self.sessions: dict[tuple[str, str], dict[str, Any]] = {}
        self.telemetry: list[tuple[str, dict[str, Any]]] = []

    async def get_profile(self, user_id: str) -> WorkerProfile | None:
        return self.profiles.get(user_id)

    async def upsert_profile(self, profile: WorkerProfile, *, expected_version: int | None) -> WorkerProfile:
        self.profiles[profile.user_id] = profile
        return profile

    async def patch_profile(self, user_id: str, patch: ProfilePatch) -> WorkerProfile:
        current = self.profiles.get(user_id, WorkerProfile(user_id=user_id))
        updated = WorkerProfile.model_validate(
            {
                **current.model_dump(),
                **patch.model_dump(exclude_unset=True),
                "version": current.version + 1,
            }
        )
        await self.upsert_profile(updated, expected_version=current.version)
        return updated

    async def create_wage_entry(self, entry: WageEntry) -> tuple[WageEntry, bool]:
        key = (entry.user_id, entry.idempotency_key)
        if key in self.entries:
            return self.entries[key], False
        self.entries[key] = entry
        return entry, True

    async def list_wage_entries(
        self, user_id: str, *, start: date | None = None, end: date | None = None, limit: int = 100
    ) -> list[WageEntry]:
        return [
            entry
            for (uid, _), entry in self.entries.items()
            if uid == user_id
            and (start is None or entry.work_date >= start)
            and (end is None or entry.work_date <= end)
        ][:limit]

    async def save_confirmation(self, pending: PendingConfirmation) -> None:
        key = (pending.user_id, pending.confirmation_id)
        if key in self.pending:
            raise FakeFailure(ErrorCode.CONFLICT)
        self.pending[key] = pending.model_copy(deep=True)

    async def get_confirmation(self, user_id: str, confirmation_id: str) -> PendingConfirmation | None:
        return self.pending.get((user_id, confirmation_id))

    async def resolve_confirmation(self, user_id: str, confirmation_id: str) -> bool:
        pending = self.pending.get((user_id, confirmation_id))
        if pending is None or pending.resolved or pending.expires_at <= utcnow():
            return False
        pending.resolved = True
        return True

    async def get_session(self, user_id: str, session_id: str) -> dict[str, Any] | None:
        return self.sessions.get((user_id, session_id))

    async def save_session(self, user_id: str, session_id: str, data: dict[str, Any]) -> None:
        self.sessions[(user_id, session_id)] = data

    async def record_execution(self, user_id: str, record: dict[str, Any]) -> None:
        self.telemetry.append((user_id, record))


class FakeContext:
    def __init__(
        self, principal: Principal, *, request_id: str | None = None, model_limit: int = 3, tool_limit: int = 8
    ) -> None:
        self.principal = principal
        self.request_id = request_id or uuid4().hex
        self.trace_id = "fake-trace"
        self.model_limit = model_limit
        self.tool_limit = tool_limit
        self.model_calls = 0
        self.tools: list[str] = []
        self.usage: list[ModelUsage] = []

    def charge_model_call(self, usage: ModelUsage | None = None) -> None:
        if usage is None:
            if self.model_calls >= self.model_limit:
                raise FakeFailure(ErrorCode.BUDGET_EXCEEDED)
            self.model_calls += 1
        else:
            self.usage.append(usage)

    def charge_tool(self, tool_name: str) -> None:
        if len(self.tools) >= self.tool_limit:
            raise FakeFailure(ErrorCode.BUDGET_EXCEEDED)
        self.tools.append(tool_name)

    def remaining_seconds(self) -> float:
        return 10

    def snapshot(self) -> dict[str, Any]:
        return {"model_calls": self.model_calls, "tool_calls": len(self.tools), "tools_used": self.tools}


class FakeLLM:
    def __init__(self, *outputs: BaseModel | Exception) -> None:
        self.outputs = list(outputs)
        self.calls: list[dict[str, Any]] = []

    async def generate_structured(self, **kwargs: Any) -> StructuredOutput:
        self.calls.append(kwargs)
        output = self.outputs.pop(0)
        if isinstance(output, Exception):
            raise output
        return StructuredOutput(output, ModelUsage("fake-model", None, None, None, 0, None))


class FakeApplier:
    def __init__(self, repo: FakeRepo) -> None:
        self.repo = repo
        self.calls: list[tuple[Principal, ProposedStateChange]] = []

    async def apply(self, principal: Principal, change: ProposedStateChange, *, request_id: str) -> AgentResult:
        self.calls.append((principal, change))
        if change.kind == StateChangeKind.WAGE_RECORD_CREATE:
            draft = WageEntryDraft.model_validate(change.payload)
            entry, _ = await self.repo.create_wage_entry(
                WageEntry(
                    **draft.model_dump(),
                    user_id=principal.user_id,
                    entry_id=uuid4().hex,
                    idempotency_key=change.change_id,
                    source_request_id=request_id,
                )
            )
            return AgentResult(
                status=ExecutionStatus.SUCCESS,
                agent="PersonalAssistantAgent",
                intent=Intent.DAILY_WAGE_RECORD,
                user_message="saved",
                data={"entry": entry.model_dump(mode="json")},
            )
        if change.kind == StateChangeKind.LANGUAGE_SET:
            preference = Language(change.payload["preferred_language"])
            profile = self.repo.profiles.setdefault(principal.user_id, WorkerProfile(user_id=principal.user_id))
            profile.preferred_language = preference
            profile.language_confirmed = True
            script = Script(change.payload.get("preferred_script", "native"))
            profile.preferred_script = script
            profile.ui.language = preference
            profile.ui.script = script
            profile.ui.direction = text_direction(preference, script)
            return AgentResult(
                status=ExecutionStatus.SUCCESS,
                agent="PersonalAssistantAgent",
                intent=Intent.LANGUAGE_SELECTION,
                user_message="saved",
                data={"profile": profile.model_dump(mode="json")},
            )
        profile = await self.repo.patch_profile(principal.user_id, ProfilePatch.model_validate(change.payload))
        return AgentResult(
            status=ExecutionStatus.SUCCESS,
            agent="PersonalAssistantAgent",
            intent=Intent.PROFILE_UPDATE,
            user_message="saved",
            data={"profile": profile.model_dump(mode="json")},
        )
