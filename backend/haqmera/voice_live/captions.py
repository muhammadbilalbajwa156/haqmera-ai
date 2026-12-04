"""Bounded copy of live PCM used for same-audio Cloud STT captions."""

from io import BytesIO
from wave import open as open_wave

from haqmera.voice_live.config import INPUT_RATE

_BYTES_PER_SECOND = INPUT_RATE * 2


class CaptionAudio:
    def __init__(self, max_seconds: int) -> None:
        self.limit = max_seconds * _BYTES_PER_SECOND
        self.audio = bytearray()
        self.active = False
        self.overflow = False

    def add(self, frame: bytes) -> None:
        if self.overflow:
            return
        self.audio.extend(frame)
        if self.active and len(self.audio) > self.limit:
            self.audio.clear()
            self.overflow = True
        elif not self.active:
            del self.audio[: max(0, len(self.audio) - _BYTES_PER_SECOND)]

    def start(self) -> None:
        self.active = True

    def end(self) -> bytes:
        audio = bytes(self.audio) if self.active else b""
        self.audio.clear()
        self.active = self.overflow = False
        return audio


def as_wav(pcm: bytes) -> bytes:
    buffer = BytesIO()
    with open_wave(buffer, "wb") as wav:
        wav.setparams((1, 2, INPUT_RATE, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)
    return buffer.getvalue()
