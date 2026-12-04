"""Instance-wide overrides scoped to the current HTTP request or WebSocket."""

from contextvars import ContextVar
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

Feature = Literal["live_voice", "legal_library", "push", "maps_routes", "voice_reference_client"]
overrides: ContextVar[dict[Feature, bool] | None] = ContextVar("haqmera_feature_overrides", default=None)


class FeatureDefaults(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    live_voice: bool = Field(False, validation_alias="VOICE_LIVE_ENABLED")
    legal_library: bool = Field(False, validation_alias="LEGAL_LIBRARY_ENABLED")
    push: bool = Field(False, validation_alias="PUSH_ENABLED")
    maps_routes: bool = Field(False, validation_alias="PLACES_ROUTES_ENABLED")
    voice_reference_client: bool = Field(False, validation_alias="VOICE_LIVE_REFERENCE_CLIENT")


def effective_flags(saved: dict[Feature, bool], *, production: bool) -> dict[Feature, bool]:
    config = FeatureDefaults()
    defaults = config.model_dump()
    if not production and "voice_reference_client" not in config.model_fields_set:
        defaults["voice_reference_client"] = True
    return {**defaults, **saved}


def runtime_override(name: Feature) -> bool | None:
    return (overrides.get() or {}).get(name)


def runtime_flag(name: Feature, default: bool) -> bool:
    value = runtime_override(name)
    return default if value is None else value
