"""Transport settings owned separately from the frozen application settings."""

from pydantic import Field

from haqmera.config import Settings


class RuntimeSettings(Settings):
    cors_origins: list[str] = Field(default_factory=list)
    enable_agent_observatory: bool = False
    firebase_check_revoked: bool = True  # Legacy setting is accepted. Revocation checks are enforced.
    local_data_file: str | None = None
    max_body_bytes: int = Field(default=65536, ge=1024, le=1048576)
