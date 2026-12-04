"""Run typed specialists with ADK's custom agent lifecycle."""

from abc import abstractmethod
from collections.abc import AsyncGenerator
from contextlib import aclosing
from uuid import uuid4

from google.adk.agents import BaseAgent, InvocationContext
from google.adk.events import Event
from google.adk.sessions import InMemorySessionService, Session
from pydantic import Field, SkipValidation

from haqmera.core.interfaces import AgentDeps
from haqmera.schemas.envelope import AgentResult, TaskEnvelope
from haqmera.schemas.registry import AgentRegistration


class SpecialistInvocation(InvocationContext):
    task: TaskEnvelope = Field(exclude=True, repr=False)
    deps: SkipValidation[AgentDeps] = Field(exclude=True, repr=False)


class ADKSpecialist(BaseAgent):
    registration: AgentRegistration

    async def run(self, task: TaskEnvelope, deps: AgentDeps) -> AgentResult:
        invocation_id = uuid4().hex
        ctx = SpecialistInvocation(
            invocation_id=invocation_id,
            agent=self,
            session_service=InMemorySessionService(),
            session=Session(id=invocation_id, app_name="haqmera", user_id="worker"),
            task=task,
            deps=deps,
        )
        async with aclosing(self.run_async(ctx)) as events:
            async for event in events:
                if isinstance(event.output, AgentResult):
                    return event.output
                if isinstance(event.output, Exception):
                    raise event.output
        raise RuntimeError("Specialist returned no result")

    async def _run_async_impl(self, ctx: InvocationContext) -> AsyncGenerator[Event, None]:
        assert isinstance(ctx, SpecialistInvocation)
        try:
            result = await self.execute(ctx.task, ctx.deps)
        except Exception as exc:
            # Keep raw exceptions out of ADK's span exception recording.
            yield Event(author=self.name, invocation_id=ctx.invocation_id, output=exc)
        else:
            yield Event(author=self.name, invocation_id=ctx.invocation_id, output=result)

    @abstractmethod
    async def execute(self, task: TaskEnvelope, deps: AgentDeps) -> AgentResult:
        raise NotImplementedError
