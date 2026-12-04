"""Guard the frozen Phase 1 contracts without requiring Agents A or B."""

from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from haqmera.config import Settings
from haqmera.schemas.common import ErrorCode, ExecutionStatus, Intent, pakistan_today
from haqmera.schemas.domain import ProfilePatch, WageEntryDraft
from haqmera.schemas.envelope import AgentMessageRequest, AgentResult


@pytest.mark.parametrize("status", [ExecutionStatus.FAILED, ExecutionStatus.PERMISSION_DENIED])
def test_agent_failure_requires_error_code(status: ExecutionStatus) -> None:
    fields = {
        "status": status,
        "agent": "PersonalAssistantAgent",
        "intent": Intent.WAGE_HISTORY,
        "user_message": "Try later",
    }
    with pytest.raises(ValidationError, match="must carry an error_code"):
        AgentResult(**fields)
    assert AgentResult(**fields, error_code=ErrorCode.FORBIDDEN).error_code == ErrorCode.FORBIDDEN


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("work_date", pakistan_today() + timedelta(days=1)),
        ("currency", "USD"),
        ("amount_received_pkr", "-1"),
        ("amount_received_pkr", "0"),
        ("amount_received_pkr", "100000.01"),
        ("amount_received_pkr", "1.001"),
        ("hours_worked", "24.01"),
    ],
)
def test_invalid_wage_draft(field: str, value: object) -> None:
    valid = {"work_date": date.today(), "amount_received_pkr": "100000", "currency": "PKR", "hours_worked": "24"}
    assert WageEntryDraft.model_validate(valid).amount_received_pkr == 100000
    with pytest.raises(ValidationError) as error:
        WageEntryDraft.model_validate(valid | {field: value})
    assert error.value.errors()[0]["loc"] == (field,)


@pytest.mark.parametrize("data", [{}, {"text": "   "}, {"action_payload": {"amount": "800"}}])
def test_message_needs_text_or_action(data: dict) -> None:
    with pytest.raises(ValidationError, match="either text or action"):
        AgentMessageRequest(session_id="session", **data)


def test_explicit_action_without_text_is_valid() -> None:
    assert AgentMessageRequest(session_id="session", action=Intent.WAGE_HISTORY).text is None


@pytest.mark.parametrize("field", ["user_id", "consents", "version", "permissions", "roles"])
def test_profile_patch_rejects_server_owned_fields(field: str) -> None:
    with pytest.raises(ValidationError) as error:
        ProfilePatch.model_validate({field: "forged"})
    assert error.value.errors()[0]["type"] == "extra_forbidden"


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"storage_backend": "local-dev"}, "STORAGE_BACKEND=firestore"),
        ({"auth_mode": "dev"}, "AUTH_MODE=firebase"),
        ({"enable_dev_endpoints": True}, "dev endpoints must be disabled"),
        ({"ai_provider": "gemini_api", "gemini_api_key": None}, "GEMINI_API_KEY"),
        ({"ai_provider": "vertex", "google_cloud_project": None}, "GOOGLE_CLOUD_PROJECT"),
    ],
)
def test_settings_production_guards(overrides: dict, message: str) -> None:
    valid = {
        "environment": "production",
        "ai_provider": "disabled",
        "storage_backend": "firestore",
        "auth_mode": "firebase",
        "enable_dev_endpoints": False,
    }
    assert Settings(_env_file=None, **valid).environment == "production"
    with pytest.raises(ValidationError, match=message):
        Settings(_env_file=None, **(valid | overrides))
