"""Limits for bounded, turn-based voice requests."""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from haqmera.voice.persona import CustomVoiceSettings

MAX_AUDIO_BYTES = 1024 * 1024
MAX_MULTIPART_BYTES = MAX_AUDIO_BYTES + 8192


class VoiceSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="VOICE_", extra="ignore")

    session_ttl_seconds: int = Field(default=900, ge=30, le=3600)
    max_audio_bytes: int = Field(default=MAX_AUDIO_BYTES, ge=1024, le=MAX_AUDIO_BYTES)
    max_audio_seconds: int = Field(default=30, ge=1, le=55)
    custom_voice: CustomVoiceSettings = Field(default_factory=CustomVoiceSettings, exclude=True)
    stt_wage_adaptation: bool = True
    max_operations: int = Field(default=48, ge=4, le=100)
    session_cost_limit_usd: float = Field(default=0.12, gt=0, le=1)
    cloud_timeout_seconds: float = Field(default=10, gt=0, le=20)
    speech_rate_per_minute: int = Field(default=12, ge=1, le=30)
    speech_requests_per_day: int = Field(default=600, ge=1)  # generous daily cap; resets at Pakistan midnight
