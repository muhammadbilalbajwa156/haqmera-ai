from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

MODEL = "gemini-3.8-live"
LOCATION = "asia-south1"
INPUT_RATE = 16_000
OUTPUT_RATE = 24_000


class VoiceLiveSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="VOICE_LIVE_", env_file=".env", extra="ignore")

    enabled: bool = False
    # Serves the reference web client even in production (owner testing); off by default.
    reference_client: bool = False
    allowed_origins: list[str] = Field(default_factory=list)
    max_seconds: float = Field(default=180, gt=0, le=900)
    idle_seconds: float = Field(default=25, gt=0, le=120)
    auth_timeout_seconds: float = Field(default=5, gt=0, le=15)
    recheck_seconds: float = Field(default=20, gt=0, le=30)
    connect_timeout_seconds: float = Field(default=8, gt=0, le=30)
    reconnect_seconds: float = Field(default=15, gt=0, le=60)
    max_connections: int = Field(default=16, ge=1, le=128)
    sessions_per_day: int = Field(default=30, ge=1)  # per worker; resets at Pakistan midnight
    caption_max_seconds: int = Field(default=15, ge=1, le=30)
    caption_wait_seconds: float = Field(default=3.0, ge=0, le=10)
    max_turns: int = Field(default=12, ge=1, le=30)
    max_tools: int = Field(default=12, ge=1, le=30)
    max_rights_calls: int = Field(default=2, ge=0, le=5)
    max_input_seconds: int = Field(default=120, ge=1, le=600)
    max_output_seconds: int = Field(default=90, ge=1, le=300)
    max_estimated_usd: float = Field(default=0.04, gt=0, le=1)
    # Output safety gate (O01): hold model audio until its transcript is checked against this turn's tool facts.
    gate_enabled: bool = True
    # Longest a chunk of model audio waits for its transcript before it is released unverified.
    gate_hold_seconds: float = Field(default=1.2, ge=0.1, le=3)
    # Conservative (fast) speaking rate used to map transcript length onto audio already covered by text.
    gate_chars_per_second: float = Field(default=18, ge=5, le=40)
    # Stop the provider's generation (client content) once a reply is withheld.
    gate_interrupt_model: bool = True


def reference_client_enabled(settings: VoiceLiveSettings, *, production: bool) -> bool:
    from haqmera.setup.flags import runtime_flag

    default = settings.reference_client if production or "reference_client" in settings.model_fields_set else True
    return runtime_flag("voice_reference_client", default)
