"""Validate the supported mono containers and measure audio before dispatch."""

from collections.abc import Iterator
from io import BytesIO
from math import ceil
from wave import Error as WaveError
from wave import open as open_wave

from haqmera.runtime.errors import InvalidRequest


class AudioTooLarge(InvalidRequest):
    http_status = 413
    message = "The voice recording exceeds the size limit."


class UnsupportedAudio(InvalidRequest):
    http_status = 415
    message = "Use mono WAV, MP3, WebM/Opus or Ogg/Opus audio."


class AudioTooLong(InvalidRequest):
    message = "The voice recording exceeds the duration limit."


class InvalidAudio(InvalidRequest):
    message = "The voice recording is empty or invalid."


def _require(condition: bool) -> None:
    if not condition:
        raise InvalidAudio()


def _wav(data: bytes) -> float:
    _require(data[:4] == b"RIFF" and data[8:12] == b"WAVE" and int.from_bytes(data[4:8], "little") + 8 == len(data))
    try:
        with open_wave(BytesIO(data)) as audio:
            _require(audio.getsampwidth() == 2 and audio.getnchannels() == 1)
            count, rate = audio.getnframes(), audio.getframerate()
            _require(8000 <= rate <= 48000 and len(audio.readframes(count)) == count * 2)
    except (WaveError, EOFError):
        raise InvalidAudio() from None
    return count / rate


def _mp3(data: bytes) -> float:
    offset = 0
    if data.startswith(b"ID3"):
        size = data[6:10]
        _require(len(size) == 4 and all(byte < 128 for byte in size))
        offset = 10 + sum(byte << (7 * (3 - index)) for index, byte in enumerate(size))
        if data[5] & 0x10 and data[3] == 4:
            offset += 10
    seconds = 0.0
    while offset + 4 <= len(data):
        if len(data) - offset == 128 and data[offset : offset + 3] == b"TAG":
            offset += 128
            break
        header = data[offset : offset + 4]
        version, layer = (header[1] >> 3) & 3, (header[1] >> 1) & 3
        bitrate, sample_rate = header[2] >> 4, (header[2] >> 2) & 3
        _require(
            header[0] == 255
            and header[1] & 224 == 224
            and version in {0, 2, 3}
            and layer == 1
            and 0 < bitrate < 15
            and sample_rate < 3
            and header[3] >> 6 == 3
        )
        rate = (44100, 48000, 32000)[sample_rate] // {0: 4, 2: 2, 3: 1}[version]
        rates = (
            (32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
            if version == 3
            else (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)
        )
        offset += (144000 if version == 3 else 72000) * rates[bitrate - 1] // rate + ((header[2] >> 1) & 1)
        seconds += (1152 if version == 3 else 576) / rate
    _require(offset == len(data))
    return seconds


def _opus_duration_ms(packet: bytes) -> float:
    _require(bool(packet))
    config = packet[0] >> 3
    if config < 12:
        frame_ms = (10, 20, 40, 60)[config % 4]
    elif config < 16:
        frame_ms = (10, 20)[config % 2]
    else:
        frame_ms = (2.5, 5, 10, 20)[config % 4]
    code = packet[0] & 3
    count = (packet[1] & 63) if code == 3 and len(packet) > 1 else (1, 2, 2, 0)[code]
    _require(0 < count * frame_ms <= 120)
    return count * frame_ms


def _opus_head(packet: bytes) -> int:
    _require(len(packet) >= 19 and packet[:8] == b"OpusHead" and packet[9] == 1)
    return int.from_bytes(packet[10:12], "little")


def _ogg(data: bytes) -> float:
    offset, page, packets, granule, preskip = 0, 0, 0, 0, 0
    serial = data[14:18]
    packet = bytearray()
    duration_ms = 0.0
    while offset < len(data):
        header = data[offset : offset + 27]
        _require(
            len(header) == 27
            and header[:5] == b"OggS\x00"
            and header[14:18] == serial
            and int.from_bytes(header[18:22], "little") == page
            and bool(header[5] & 1) == bool(packet)
        )
        granules = int.from_bytes(header[6:14], "little", signed=True)
        _require(granules == -1 or granules >= granule)
        granule = max(granule, granules)
        offset += 27
        laces = data[offset : offset + header[26]]
        _require(len(laces) == header[26])
        offset += len(laces)
        for size in laces:
            _require(offset + size <= len(data))
            packet.extend(data[offset : offset + size])
            offset += size
            if size < 255:
                if packets == 0:
                    preskip = _opus_head(packet)
                elif packets == 1:
                    _require(packet.startswith(b"OpusTags"))
                else:
                    duration_ms += _opus_duration_ms(packet)
                packet.clear()
                packets += 1
        end = bool(header[5] & 4)
        _require(end == (offset == len(data)))
        page += 1
    _require(not packet and packets > 2 and 0 < granule <= duration_ms * 48)
    # Clip end trimming, as the decoder will, but require the declared position to agree with packet timing.
    _require(duration_ms * 48 - granule <= 5760 and granule > preskip)
    return (granule - preskip) / 48000


def _vint(data: memoryview, offset: int, *, identity: bool = False) -> tuple[int, int, bool]:
    _require(offset < len(data) and data[offset] != 0)
    length = 9 - data[offset].bit_length()
    _require(offset + length <= len(data) and (not identity or length <= 4))
    value = int.from_bytes(data[offset : offset + length])
    if identity:
        return value, offset + length, False
    mask = (1 << (7 * length)) - 1
    return value & mask, offset + length, value & mask == mask


_SEGMENT_ID = 0x18538067
_CLUSTER_ID = 0x1F43B675
_SEGMENT_CHILDREN = frozenset(
    {
        _CLUSTER_ID,
        0x114D9B74,
        0x1549A966,
        0x1654AE6B,
        0x1C53BB6B,
        0x1941A469,
        0x1043A770,
        0x1254C367,
    }
)


def _cluster_end(data: memoryview, offset: int) -> int:
    # MediaRecorder can leave a cluster open. The next level-one element starts a sibling.
    while offset < len(data):
        tag, header, _ = _vint(data, offset, identity=True)
        if tag in _SEGMENT_CHILDREN:
            return offset
        length, content, open_ended = _vint(data, header)
        _require(not open_ended and content + length <= len(data))
        offset = content + length
    return offset


def _elements(data: memoryview, *, unknown: int | None = None) -> Iterator[tuple[int, memoryview]]:
    offset = 0
    while offset < len(data):
        tag, offset, _ = _vint(data, offset, identity=True)
        length, offset, open_ended = _vint(data, offset)
        if open_ended:
            _require(tag == unknown)
            end = _cluster_end(data, offset) if tag == _CLUSTER_ID else len(data)
        else:
            end = offset + length
        _require(end <= len(data))
        yield tag, data[offset:end]
        offset = end


def _webm_tracks(tracks: memoryview) -> int:
    entries = [dict(_elements(body)) for tag, body in _elements(tracks) if tag == 0xAE]
    _require(len(entries) == 1)
    track = entries[0]
    _require(track.get(0x86) == b"A_OPUS" and track.get(0x83) == b"\x02" and 0x63A2 in track)
    _opus_head(bytes(track[0x63A2]))
    return int.from_bytes(track.get(0xD7, b""))


def _webm_block(block: memoryview, track: int) -> tuple[int, float]:
    track_id, offset, _ = _vint(block, 0)
    _require(track_id == track and len(block) > offset + 3 and block[offset + 2] & 0x06 == 0)
    relative = int.from_bytes(block[offset : offset + 2], signed=True)
    return relative, _opus_duration_ms(block[offset + 3 :])


def _webm(data: bytes) -> float:
    top = iter(_elements(memoryview(data), unknown=_SEGMENT_ID))
    header_id, header = next(top, (0, b""))
    segment_id, segment = next(top, (0, b""))
    _require(header_id == 0x1A45DFA3 and dict(_elements(header)).get(0x4282) == b"webm")
    _require(segment_id == _SEGMENT_ID and next(top, None) is None)
    scale = 1_000_000
    track = None
    end_ms, packet_ms = 0.0, 0.0
    for tag, body in _elements(segment, unknown=_CLUSTER_ID):
        if tag == 0x1549A966:
            scale = int.from_bytes(dict(_elements(body)).get(0x2AD7B1, b"\x0f\x42\x40"))
            _require(1 <= scale <= 1_000_000_000 and packet_ms == 0)
        elif tag == 0x1654AE6B:
            _require(track is None)
            track = _webm_tracks(body)
        elif tag == _CLUSTER_ID:
            _require(track is not None and track > 0)
            timestamp = None
            for child, payload in _elements(body):
                if child == 0xE7:
                    timestamp = int.from_bytes(payload)
                    _require(len(payload) <= 8)
                    continue
                if child == 0xA0:
                    payload = dict(_elements(payload)).get(0xA1)
                    _require(payload is not None)
                elif child != 0xA3:
                    continue
                _require(timestamp is not None)
                relative, frames = _webm_block(payload, track)
                packet_ms += frames
                end_ms = max(end_ms, (timestamp + relative) * scale / 1_000_000 + frames)
    _require(packet_ms > 0)
    # Cover both timeline gaps and overlapping blocks when bounding a recording.
    return max(end_ms, packet_ms) / 1000


_FORMATS = {
    "audio/wav": _wav,
    "audio/wave": _wav,
    "audio/x-wav": _wav,
    "audio/mpeg": _mp3,
    "audio/mp3": _mp3,
    "audio/ogg": _ogg,
    "application/ogg": _ogg,
    "audio/webm": _webm,
}


def duration_ms(audio: bytes, content_type: str, *, max_bytes: int, max_seconds: int) -> int:
    if len(audio) > max_bytes:
        raise AudioTooLarge()
    parser = _FORMATS.get(content_type.split(";", 1)[0].strip().lower())
    if parser is None:
        raise UnsupportedAudio()
    measured = parser(audio)
    if measured <= 0:
        raise InvalidAudio()
    if measured > max_seconds:
        raise AudioTooLong()
    return ceil(round(measured * 1000, 6))
