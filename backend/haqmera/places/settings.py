from decimal import Decimal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Global first paid tier, retrieved 2026-12-01.
# https://developers.google.com/maps/billing-and-pricing/pricing
TEXT_SEARCH_USD = Decimal("0.032")
ROUTE_ELEMENT_USD = Decimal("0.005")


class PlacesSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PLACES_", env_file=".env", extra="ignore")

    project: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9-]{4,29}$")
    text_search_enabled: bool = False
    routes_enabled: bool = False
    timeout_seconds: float = Field(default=2.5, gt=0, le=10)
    request_cost_limit_usd: Decimal = Field(default=Decimal("0.04"), ge=0, le=Decimal("0.10"))
    max_route_destinations: int = Field(default=8, ge=1, le=20)
    max_nearby_km: int = Field(default=30, ge=1, le=100)
    rate_per_minute: int = Field(default=6, ge=1, le=60)
    place_id_ttl_seconds: int = Field(default=86400, ge=1, le=604800)
