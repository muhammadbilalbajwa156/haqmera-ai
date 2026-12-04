from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from haqmera.setup.flags import runtime_override


class PushSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PUSH_", extra="ignore")

    enabled: bool = False
    project: str = Field(default="", pattern=r"^(?:[a-z][a-z0-9-]{4,28}[a-z0-9])?$")
    validate_only: bool = True
    scan_limit: int = Field(120, ge=1, le=250)
    max_sends: int = Field(30, ge=1, le=100)
    max_age_hours: int = Field(24, ge=1, le=24)
    http_timeout_seconds: float = Field(5, ge=1, le=15)

    @model_validator(mode="after")
    def require_project(self) -> "PushSettings":
        if self.enabled and not self.project:
            raise ValueError("Push delivery requires an FCM project.")
        return self


def push_settings() -> PushSettings:
    return _push_settings(runtime_override("push"))


@lru_cache(maxsize=3)
def _push_settings(enabled: bool | None) -> PushSettings:
    return PushSettings() if enabled is None else PushSettings(enabled=enabled)
