from typing import Annotated, Literal

from pydantic import Field, Strict, TypeAdapter, ValidationError

from haqmera.schemas.common import Language, StrictModel

MAX_CONTROL_BYTES = 12_288
MAX_AUDIO_BYTES = 3_200  # At most 100 ms per frame.
ResourceId = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._~-]+$")]


class SocketStop(Exception):
    def __init__(self, code: str, close_code: int, *, fallback: bool = False) -> None:
        super().__init__(code)
        self.code = code
        self.close_code = close_code
        self.fallback = fallback


class Start(StrictModel):
    type: Literal["start"]
    token: str = Field(min_length=1, max_length=8192, pattern=r"^\S+$")
    session_id: ResourceId
    language: Language | None = None
    resume_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    resume: Annotated[bool, Strict()] = False


class Control(StrictModel):
    type: Literal["audio_end", "interrupt", "end"]


_CONTROL = TypeAdapter(Control)


def parse_start(message: dict) -> Start:
    try:
        return Start.model_validate_json(_text(message))
    except (ValidationError, ValueError):
        raise SocketStop("UNAUTHENTICATED", 4401) from None


def parse_frame(message: dict) -> bytes | Control:
    if (audio := message.get("bytes")) is not None:
        if not 2 <= len(audio) <= MAX_AUDIO_BYTES or len(audio) % 2:
            raise SocketStop("INVALID_AUDIO", 4400)
        return audio
    try:
        return _CONTROL.validate_json(_text(message))
    except (ValidationError, ValueError):
        raise SocketStop("INVALID_FRAME", 4400) from None


def _text(message: dict) -> str:
    value = message.get("text")
    if value is None or len(value.encode()) > MAX_CONTROL_BYTES:
        raise ValueError
    return value
