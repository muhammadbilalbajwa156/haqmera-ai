"""Specialist agent registration contract. OWNER: parent/integrator (shared interface)."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from haqmera.schemas.common import Intent, StrictModel
from haqmera.schemas.envelope import Permission


class ModelTier(StrEnum):
    NONE = "none"  # deterministic only
    LIGHTWEIGHT = "lightweight"
    ROUTER = "router"
    REASONING = "reasoning"


class ExecutionPolicy(StrEnum):
    DETERMINISTIC = "deterministic"
    MODEL_ASSISTED = "model_assisted"  # model parses/phrases; code decides and calculates
    NOT_IMPLEMENTED = "not_implemented"


class AgentRegistration(StrictModel):
    name: str = Field(pattern="^[A-Z][A-Za-z]+Agent$")
    description: str = Field(max_length=300)
    capabilities: list[str]
    supported_intents: list[Intent] = Field(min_length=1)
    required_permissions: list[Permission]
    input_schema: str
    output_schema: str
    model_tier: ModelTier
    tools: list[str] = Field(default_factory=list)
    timeout_seconds: float = Field(gt=0, le=60)
    max_model_calls: int = Field(ge=0, le=5)
    policy: ExecutionPolicy
    implemented: bool
