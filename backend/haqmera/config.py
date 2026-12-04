"""Typed settings loaded from the environment and the working directory .env file."""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AIProvider(StrEnum):
    VERTEX = "vertex"  # Google Cloud ADC (no API key) -> bills the GCP project's billing account
    GEMINI_API = "gemini_api"  # Gemini Developer API with GEMINI_API_KEY
    DISABLED = "disabled"  # deterministic-only mode (tests / credits exhausted); never silently chosen


class Environment(StrEnum):
    PRODUCTION = "production"
    DEVELOPMENT = "development"
    TEST = "test"


class StorageBackend(StrEnum):
    FIRESTORE = "firestore"
    LOCAL_DEV = "local-dev"  # in-memory/JSON; refused when ENVIRONMENT=production


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    environment: Environment = Environment.DEVELOPMENT
    ai_provider: AIProvider = AIProvider.VERTEX
    google_cloud_project: str | None = None
    google_cloud_location: str = "global"
    gemini_api_key: SecretStr | None = None

    router_model: str = "gemini-3.5-flash-lite"  # measured best on held-out: see docs/MODEL_CONFIGURATION.md
    lightweight_model: str = "gemini-3.5-flash-lite"
    reasoning_model: str = "gemini-3.8-flash"
    live_model: str | None = None  # Phase 2+; must be verified before use
    # Ordered fallback models tried within the same request when the configured model is busy, rate-limited or
    # times out (e.g. Gemini API free tier 503 "high demand"). Empty keeps the single-attempt behaviour.
    model_fallbacks: list[str] = Field(default_factory=list, max_length=4)
    # Second model raced against a slow spoken-answer request; empty disables the race.
    voice_backup_model: str = "gemini-3.5-flash"

    max_model_calls_per_request: int = Field(default=3, ge=0, le=20)
    max_tool_calls_per_request: int = Field(default=8, ge=0, le=50)
    request_cost_limit_usd: float = Field(default=0.01, ge=0, le=5)
    request_timeout_seconds: float = Field(default=25, gt=0, le=120)
    model_timeout_seconds: float = Field(default=12, gt=0, le=60)
    model_max_retries: int = Field(default=1, ge=0, le=5)  # each transport attempt counts against the request budget
    max_concurrent_model_calls: int = Field(default=16, ge=1, le=256)
    rate_limit_per_minute: int = Field(default=60, ge=1)
    # Generous per-user daily cap on paid (model / provider) requests; resets at Pakistan midnight.
    paid_requests_per_day: int = Field(default=300, ge=1)

    storage_backend: StorageBackend = StorageBackend.LOCAL_DEV
    firebase_project_id: str | None = None
    protected_demo_uids: list[str] = Field(default_factory=list)
    auth_mode: str = Field(default="dev", pattern="^(firebase|dev)$")  # "dev" refused in production
    dev_auth_secret: SecretStr | None = None
    confirmation_ttl_seconds: int = Field(default=900, ge=60)
    history_max_messages: int = Field(default=6, ge=0, le=30)

    enable_dev_endpoints: bool = False
    # Phase 3: private object storage and the durable scheduler.
    evidence_bucket: str | None = None  # Private bucket with evidence/ and reports/ prefixes
    scheduler_audience: str | None = None  # OIDC audience expected on /internal/jobs/* (the service URL)
    scheduler_service_account: str | None = None  # only this identity may call /internal/jobs/*
    otel_exporter: str = Field(default="console", pattern="^(none|console|gcp)$")
    pricing_table_path: str = "backend/haqmera/observability/pricing.json"

    @model_validator(mode="after")
    def production_guards(self) -> Settings:
        if self.environment == Environment.PRODUCTION:
            if self.storage_backend != StorageBackend.FIRESTORE:
                raise ValueError("production requires STORAGE_BACKEND=firestore (no silent in-memory storage)")
            if self.auth_mode != "firebase":
                raise ValueError("production requires AUTH_MODE=firebase")
            if self.enable_dev_endpoints:
                raise ValueError("dev endpoints must be disabled in production")
        if self.ai_provider == AIProvider.GEMINI_API and self.gemini_api_key is None:
            raise ValueError("AI_PROVIDER=gemini_api requires GEMINI_API_KEY")
        if self.ai_provider == AIProvider.VERTEX and not self.google_cloud_project:
            raise ValueError("AI_PROVIDER=vertex requires GOOGLE_CLOUD_PROJECT")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
