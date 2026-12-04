"""The registered runtime agents (Personal Assistant and Rights & Resolution) and their limits."""

from haqmera.agents.adk import ADKSpecialist
from haqmera.agents.available import UnavailableAgent
from haqmera.agents.diary import DIARY_TOOLS
from haqmera.agents.help_nearby import HELP_NEARBY_TOOL
from haqmera.agents.personal_assistant import PERSONAL_ASSISTANT_INTENTS, PersonalAssistantAgent
from haqmera.agents.rights_resolution import RIGHTS_INTENTS, RIGHTS_TOOLS, RightsResolutionAgent
from haqmera.core.interfaces import SpecialistAgent
from haqmera.schemas.common import Intent
from haqmera.schemas.envelope import Permission
from haqmera.schemas.registry import AgentRegistration, ExecutionPolicy, ModelTier


class AgentRegistry:
    def __init__(self) -> None:
        self._by_name: dict[str, SpecialistAgent] = {}
        self._by_intent: dict[Intent, SpecialistAgent] = {}

    def register(self, agent: SpecialistAgent) -> None:
        registration = agent.registration
        if registration.name in self._by_name or set(registration.supported_intents) & self._by_intent.keys():
            raise ValueError("Duplicate agent registration")
        self._by_name[registration.name] = agent
        for intent in registration.supported_intents:
            self._by_intent[intent] = agent

    def for_intent(self, intent: Intent) -> SpecialistAgent | None:
        return self._by_intent.get(intent)

    def registrations(self) -> list[AgentRegistration]:
        return [agent.registration.model_copy(deep=True) for agent in self._by_name.values()]


def _register(
    registry: AgentRegistry,
    agent_type: type[ADKSpecialist],
    name: str,
    description: str,
    intents: list[Intent],
    capabilities: list[str],
    *,
    permissions: tuple[Permission, ...] = (),
    tools: tuple[str, ...] = (),
    timeout: float = 1,
    model_tier: ModelTier = ModelTier.NONE,
) -> None:
    implemented = agent_type is not UnavailableAgent
    policy = ExecutionPolicy.DETERMINISTIC if implemented else ExecutionPolicy.NOT_IMPLEMENTED
    if model_tier != ModelTier.NONE:
        policy = ExecutionPolicy.MODEL_ASSISTED
    registration = AgentRegistration(
        name=name,
        description=description,
        capabilities=capabilities,
        supported_intents=intents,
        required_permissions=list(permissions),
        input_schema="TaskEnvelope",
        output_schema="AgentResult",
        model_tier=model_tier,
        tools=list(tools),
        timeout_seconds=timeout,
        max_model_calls=int(model_tier != ModelTier.NONE),
        policy=policy,
        implemented=implemented,
    )
    registry.register(agent_type(name=name, description=description, registration=registration))


def default_registry() -> AgentRegistry:
    """Exactly three runtime AI agents exist: HaqMeraCore (the root, not registered here), the Personal
    Assistant Agent and the Rights & Resolution Agent. Everything else is a deterministic tool or workflow."""
    registry = AgentRegistry()
    _register(
        registry,
        PersonalAssistantAgent,
        "PersonalAssistantAgent",
        "Worker-facing assistant: language, onboarding, profile, wages, HaqDiary, tour, help and emergency guidance.",
        PERSONAL_ASSISTANT_INTENTS,
        [
            "language_selection",
            "onboarding",
            "profile_patch",
            "wage_record",
            "diary_record",
            "alerts_review",
            "reminder_setup",
            "report_request",
            "wage_history",
            "contract_wage_comparison",
            "overtime_analysis",
            "app_tour",
            "general_help",
            "emergency_guidance",
        ],
        permissions=(Permission.PROFILE_READ,),
        tools=("list_wage_entries", "list_diary_records", "wage_calculator", *DIARY_TOOLS, HELP_NEARBY_TOOL),
        timeout=15,
        model_tier=ModelTier.LIGHTWEIGHT,
    )
    _register(
        registry,
        RightsResolutionAgent,
        "RightsResolutionAgent",
        "Verified labour-rights guidance, draft preparation, evidence review, case tracking and referrals.",
        RIGHTS_INTENTS,
        ["labour_rights", "employment_contract", "evidence", "complaints", "help_centres", "navigation"],
        tools=tuple(dict.fromkeys(tool for bucket in RIGHTS_TOOLS.values() for tool in bucket)),
        timeout=15,
        model_tier=ModelTier.REASONING,
    )
    return registry
