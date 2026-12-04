"""Honest response for capabilities that are registered but not built yet (never simulated success)."""

from haqmera.agents.adk import ADKSpecialist
from haqmera.core.interfaces import AgentDeps
from haqmera.core.localization import locale_of, tr
from haqmera.schemas.common import ErrorCode, ExecutionStatus
from haqmera.schemas.envelope import AgentResult, TaskEnvelope


class UnavailableAgent(ADKSpecialist):
    async def execute(self, task: TaskEnvelope, deps: AgentDeps) -> AgentResult:
        return AgentResult(
            status=ExecutionStatus.FEATURE_NOT_IMPLEMENTED,
            agent=self.name,
            intent=task.primary_intent,
            error_code=ErrorCode.FEATURE_NOT_IMPLEMENTED,
            user_message=tr(locale_of(task), "unimplemented"),
        )
