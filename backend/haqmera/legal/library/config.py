"""Opt-in, bounded configuration for the single approved search collection."""

from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import Field, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from haqmera.setup.flags import runtime_override

DE_HOST = "https://discoveryengine.googleapis.com"
# Enterprise general pricing, Google Cloud pricing page checked 2026-12-01.
SEARCH_COST_USD = Decimal("0.004")


class LegalLibrarySettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LEGAL_LIBRARY_", extra="ignore", allow_inf_nan=False)

    enabled: bool = False
    project: str = Field(default="", pattern=r"^(?:[a-z][a-z0-9-]{4,28}[a-z0-9])?$")
    project_number: str = Field(default="", pattern=r"^[0-9]*$")
    bucket: str = Field(default="", pattern=r"^[a-z0-9._-]*$")
    bucket_location: str = Field(default="", pattern=r"^[a-z0-9-]*$")
    store: str = Field(default="", pattern=r"^[a-z0-9_-]*$")
    engine: str = Field(default="", pattern=r"^[a-z0-9_-]*$")
    timeout_seconds: float = Field(default=4, gt=0, le=15)
    cost_cap_usd: Decimal = Field(default=SEARCH_COST_USD, ge=0, le=SEARCH_COST_USD)
    max_passages: int = Field(default=3, ge=1, le=5)
    language: Literal["ur", "ur-roman", "pa", "en"] = "ur"

    @model_validator(mode="after")
    def require_resources(self) -> "LegalLibrarySettings":
        if self.enabled and not all((self.project, self.project_number, self.bucket, self.store, self.engine)):
            raise ValueError("Legal search requires LEGAL_LIBRARY_PROJECT, PROJECT_NUMBER, BUCKET, STORE and ENGINE.")
        return self

    @property
    def collection(self) -> str:
        return f"projects/{self.project}/locations/global/collections/default_collection"

    @property
    def store_path(self) -> str:
        return f"{self.collection}/dataStores/{self.store}"

    @property
    def engine_path(self) -> str:
        return f"{self.collection}/engines/{self.engine}"

    @property
    def search_url(self) -> str:
        return f"{DE_HOST}/v1/{self.engine_path}/servingConfigs/default_search:search"


@lru_cache(maxsize=3)
def _library_settings(enabled: bool | None = None) -> LegalLibrarySettings:
    try:
        return LegalLibrarySettings() if enabled is None else LegalLibrarySettings(enabled=enabled)
    except ValidationError:
        # Missing search resources must not disable access to bundled legal sources.
        return LegalLibrarySettings(enabled=False)


def library_settings() -> LegalLibrarySettings:
    return _library_settings(runtime_override("legal_library"))
