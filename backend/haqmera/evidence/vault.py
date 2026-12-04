"""Private evidence publication, access, and field-by-field review."""

from __future__ import annotations

import re
import zlib
from datetime import date, timedelta
from functools import lru_cache, partial
from hashlib import sha256
from hmac import compare_digest, digest
from io import BytesIO
from secrets import token_bytes
from typing import Literal
from uuid import uuid4

from anyio import CapacityLimiter
from anyio.to_thread import run_sync
from google.api_core.exceptions import GoogleAPICallError
from google.auth.exceptions import GoogleAuthError
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from haqmera.api.artifacts import publish_artifact
from haqmera.config import Settings
from haqmera.core.phase3 import ObjectStore
from haqmera.core.phase45 import RightsStore
from haqmera.runtime.errors import Conflict, InvalidRequest, NotFound, RuntimeFailure
from haqmera.schemas.common import StrictModel, pakistan_today, utcnow
from haqmera.schemas.rights import (
    EVIDENCE_MAX_BYTES,
    EvidenceAccess,
    EvidenceCategory,
    EvidenceExtraction,
    EvidenceItem,
)
from haqmera.storage.diary import DiaryRepository
from haqmera.storage.objects import GCSObjectStore, user_prefix
from haqmera.storage.records import key_digest
from haqmera.storage.rights_store import BackendRightsStore, audit_event, evidence_access

EXTENSIONS = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "application/pdf": "pdf",
    "text/plain": "txt",
    "audio/mpeg": "mp3",
    "audio/mp4": "m4a",
    "audio/ogg": "ogg",
    "audio/wav": "wav",
}
URL_TTL = timedelta(minutes=5)
MAX_EXTRACTIONS_PER_ITEM = 20
_PROCESS_SIGNING_KEY = token_bytes(32)


class EvidenceSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    evidence_retention_days: int = Field(default=365, ge=1, le=36500)
    evidence_url_secret: SecretStr | None = Field(default=None, min_length=32)


@lru_cache(maxsize=1)
def _deployment_settings() -> EvidenceSettings:
    return EvidenceSettings()


def retention_date(settings: Settings, day: date) -> date:
    days = getattr(settings, "evidence_retention_days", None) or _deployment_settings().evidence_retention_days
    return day + timedelta(days=days)


class UploadTooLarge(InvalidRequest):
    http_status = 413
    message = "The evidence file exceeds 20 MiB."


class UnsupportedEvidence(InvalidRequest):
    http_status = 415
    message = "The evidence bytes must match a supported image, PDF, text or audio type."


class FieldReview(StrictModel):
    field_index: int = Field(ge=0, lt=40)
    decision: Literal["confirmed", "corrected", "rejected"]
    corrected_value: str | None = Field(default=None, max_length=500)


def _mp3_frame(data: bytes) -> bool:
    return (
        len(data) >= 4
        and data[0] == 0xFF
        and data[1] & 0xE0 == 0xE0
        and data[1] & 0x18 != 0x08
        and data[1] & 0x06 != 0
        and data[2] & 0xF0 not in (0x00, 0xF0)
        and data[2] & 0x0C != 0x0C
    )


def _mp3(data: bytes) -> bool:
    if data.startswith(b"ID3") and len(data) >= 10 and all(byte < 128 for byte in data[6:10]):
        tag_size = int.from_bytes(data[6:10], "big")
        tag_size = sum(((tag_size >> offset) & 0x7F) << (offset // 8 * 7) for offset in (0, 8, 16, 24))
        return _mp3_frame(data[10 + tag_size + (10 if data[5] & 0x10 else 0) :][:4])
    return _mp3_frame(data)


def _ogg(data: bytes) -> bool:
    if len(data) < 28 or not data.startswith(b"OggS\x00") or not data[5] & 0x02:
        return False
    offset = 27 + data[26]
    return data.startswith((b"OpusHead", b"\x01vorbis", b"\x7fFLAC", b"Speex   "), offset)


def _audio_mp4(data: bytes) -> bool:
    if len(data) < 16 or data[4:8] != b"ftyp":
        return False
    box_size = int.from_bytes(data[:4], "big")
    if not 16 <= box_size <= len(data):
        return False
    brands = {data[8:12]} | {data[i : i + 4] for i in range(16, box_size, 4)}
    # An explicit audio brand is sufficient. Generic MP4 needs an audio track and no video track.
    return b"hdlr\x00\x00\x00\x00\x00\x00\x00\x00vide" not in data and (
        bool(brands & {b"M4A ", b"M4B ", b"M4P "}) or b"hdlr\x00\x00\x00\x00\x00\x00\x00\x00soun" in data
    )


def _wav(data: bytes) -> bool:
    if not _complete_riff(data) or data[8:12] != b"WAVE":
        return False
    position = 12
    has_format = has_audio = False
    while position + 8 <= len(data):
        tag = data[position : position + 4]
        length = int.from_bytes(data[position + 4 : position + 8], "little")
        start = position + 8
        position = start + length + length % 2
        if position > len(data):
            return False
        if tag == b"fmt ":
            has_format = length >= 16 and all(
                int.from_bytes(data[start + offset : start + offset + width], "little") > 0
                for offset, width in ((0, 2), (2, 2), (4, 4), (12, 2))
            )
        elif tag == b"data":
            has_audio = has_format and length > 0
    return has_format and has_audio and position == len(data)


def _complete_riff(data: bytes) -> bool:
    return len(data) >= 12 and data[:4] == b"RIFF" and int.from_bytes(data[4:8], "little") + 8 == len(data)


# Deterministic active-content screening (not an antivirus; there is no scanner in this infrastructure, so
# scan_status stays "not_scanned"). PDFs carrying scripts, launch actions, embedded files, rich media or XFA
# forms are refused; images must fully decode within a pixel budget and must not carry a second document.
_PDF_ACTIVE = re.compile(rb"/(?:JavaScript|JS|Launch|EmbeddedFiles?|RichMedia|XFA|SubmitForm|ImportData)(?![A-Za-z])")
_PDF_NAME_ESCAPE = re.compile(rb"#([0-9A-Fa-f]{2})")
_POLYGLOT = re.compile(rb"%PDF-|<script|<html|<svg|<\?php", re.IGNORECASE)
_MAX_IMAGE_PIXELS = 40_000_000
_VALIDATION_WORKERS = CapacityLimiter(2)
_PDF_HEADER = re.compile(rb"%PDF-[0-9]\.[0-9][ \t]*[\r\n]")
_PDF_TAIL = re.compile(rb"(?:^|[\r\n])startxref\s+([0-9]{1,8})\s+(%%EOF)[\x00\t\n\x0c\r ]*\Z")
_PDF_XREF_TABLE = re.compile(rb"xref\s+[0-9]{1,8}[ \t]+[0-9]{1,8}[ \t]*[\r\n]+[0-9]{10} [0-9]{5} [fn][ \r\n]")
_PDF_TRAILER = re.compile(rb"[\r\n][\x00\t\x0c ]*trailer\s*<<")
_PDF_TRAILER_END = re.compile(rb">>[\x00\t\n\x0c\r ]*\Z")
_PDF_XREF_STREAM = re.compile(rb"[0-9]{1,10}\s+[0-9]{1,5}\s+obj\s*<<")
_PDF_STREAM_START = re.compile(rb">>\s*stream[\r\n]")
_PDF_STREAM_END = re.compile(rb"[\r\n]endstream\s+endobj[\x00\t\n\x0c\r ]*\Z")
_PDF_XREF_TYPE = re.compile(rb"/Type\s*/XRef(?=[\x00\t\n\x0c\r /<>\[\]()])")


def _check_pdf_structure(data: bytes) -> None:
    # Read the final revision's footer without parsing PDF objects or inflating any streams.
    if not _PDF_HEADER.match(data, 0, 32):
        raise UnsupportedEvidence()
    tail_start = max(0, len(data) - 2176)
    footer = _PDF_TAIL.search(data, tail_start)
    if footer is None or len(data) - footer.start(2) > 2048:
        raise UnsupportedEvidence()
    offset = int(footer[1])
    if not 0 < offset < footer.start():
        raise UnsupportedEvidence()
    if _PDF_XREF_TABLE.match(data, offset):
        trailer = _PDF_TRAILER.search(data, offset, footer.start())
        if trailer and _PDF_TRAILER_END.search(data, trailer.end(), footer.start()):
            return
    elif _PDF_XREF_STREAM.match(data, offset):
        # Modern PDFs can store the trailer dictionary in the cross-reference stream object.
        stream = _PDF_STREAM_START.search(data, offset, min(offset + 65536, footer.start()))
        if (
            stream
            and _PDF_XREF_TYPE.search(data, offset, stream.start())
            and _PDF_STREAM_END.search(data, stream.start(), footer.start())
        ):
            return
    raise UnsupportedEvidence()


def _name_char(c: int) -> bytes:
    # A PDF name may spell any character as #xx; match every spelling.
    return b"(?:" + re.escape(bytes([c])) + b"|#" + (b"%02x" % c) + b"|#" + (b"%02X" % c) + b")"


_PDF_OBJSTM = re.compile(rb"/" + b"".join(_name_char(c) for c in b"ObjStm") + rb"(?![A-Za-z0-9#])")
_PDF_STREAM_KEYWORD = re.compile(rb"stream\r?\n")
_PDF_FILTER = re.compile(rb"/Filter\s*(\[[^\]]{0,200}\]|/[A-Za-z0-9#]+)")
_PDF_DECODE_PARMS = re.compile(rb"/(?:DecodeParms|DP)(?![A-Za-z0-9])")
_MAX_OBJSTM_INFLATED = 16 * 1024 * 1024


def _object_stream_bodies(data: bytes):
    """Yield the decoded bodies of object streams, where indirect dictionaries (and their action names) can hide.

    Only unfiltered or plain FlateDecode object streams are accepted; anything that cannot be decoded within a fixed
    budget (other filters, predictors, encryption, truncation) is refused rather than skipped.
    """
    # Encrypted object streams do not inflate and are therefore refused.
    budget = _MAX_OBJSTM_INFLATED
    for match in _PDF_OBJSTM.finditer(data):
        keyword = _PDF_STREAM_KEYWORD.search(data, match.end())
        end = data.find(b"endstream", keyword.end()) if keyword else -1
        if keyword is None or end < 0:
            raise UnsupportedEvidence()
        if b"endobj" in data[match.end() : keyword.start()]:
            continue  # the name is not this object's stream type (e.g. text in another object)
        header = _PDF_NAME_ESCAPE.sub(
            lambda m: bytes([int(m.group(1), 16)]), data[max(0, data.rfind(b"obj", 0, match.start())) : keyword.start()]
        )
        if _PDF_DECODE_PARMS.search(header):
            raise UnsupportedEvidence()
        raw = data[keyword.end() : end].removesuffix(b"\n").removesuffix(b"\r")
        filters = _PDF_FILTER.findall(header)
        if not filters:
            body = raw
        elif len(filters) == 1 and filters[0].strip(b"[] \t\r\n") in {b"/FlateDecode", b"/Fl"}:
            inflater = zlib.decompressobj()
            try:
                body = inflater.decompress(raw, budget + 1)
            except zlib.error:
                raise UnsupportedEvidence() from None
            if not inflater.eof or inflater.unconsumed_tail or inflater.unused_data.strip():
                raise UnsupportedEvidence()
        else:
            raise UnsupportedEvidence()
        budget -= len(body)
        if budget < 0:
            raise UnsupportedEvidence()
        yield body


def _screen_active_content(data: bytes, content_type: str) -> None:
    if content_type == "application/pdf":
        _check_pdf_structure(data)
        for body in (data, *_object_stream_bodies(data)):
            names = _PDF_NAME_ESCAPE.sub(lambda m: bytes([int(m.group(1), 16)]), body)
            if _PDF_ACTIVE.search(names):
                raise UnsupportedEvidence()
    elif content_type.startswith("image/"):
        if (content_type == "image/jpeg" and not data.endswith(b"\xff\xd9")) or _POLYGLOT.search(data):
            raise UnsupportedEvidence()
        from PIL import Image

        try:
            with Image.open(BytesIO(data)) as image:
                if image.width * image.height > _MAX_IMAGE_PIXELS:
                    raise UnsupportedEvidence()
                image.verify()
            with Image.open(BytesIO(data)) as image:
                image.load()
        except UnsupportedEvidence:
            raise
        except Exception:
            raise UnsupportedEvidence() from None


def check_content(data: bytes, content_type: str | None) -> None:
    if not data:
        raise InvalidRequest()
    if len(data) > EVIDENCE_MAX_BYTES:
        raise UploadTooLarge()
    riff = data.startswith(b"RIFF")
    signatures = {
        "image/jpeg": data.startswith(b"\xff\xd8\xff"),
        "image/png": data.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/webp": _complete_riff(data) and data[8:12] == b"WEBP",
        "application/pdf": data.startswith(b"%PDF-"),
    }
    if signatures.get(content_type):
        _screen_active_content(data, content_type)
        return
    if content_type == "audio/mpeg" and _mp3(data):
        return
    if content_type == "audio/ogg" and _ogg(data):
        return
    if content_type == "audio/mp4" and _audio_mp4(data):
        return
    if content_type == "audio/wav" and _wav(data):
        return
    riff_media = riff and data[8:12] in {b"WEBP", b"WAVE"}
    if content_type == "text/plain" and not (riff_media or any(signatures.values())):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise UnsupportedEvidence() from None
        if text.strip() and all(char in "\t\n\r" or (ord(char) >= 32 and not 127 <= ord(char) <= 159) for char in text):
            return
    raise UnsupportedEvidence()


async def validate_upload(data: bytes, content_type: str) -> None:
    await run_sync(check_content, data, content_type, limiter=_VALIDATION_WORKERS)


class EvidenceVault:
    def __init__(self, store: RightsStore, objects: ObjectStore, settings: Settings) -> None:
        self.store = store
        self.objects = objects
        self.settings = settings
        secret = getattr(settings, "evidence_url_secret", None) or _deployment_settings().evidence_url_secret
        self._key = secret.get_secret_value().encode() if secret else _PROCESS_SIGNING_KEY

    @staticmethod
    def _validate_path(item: EvidenceItem, uid: str) -> None:
        if item.user_id != uid or item.storage_path != f"{user_prefix('evidence', uid)}{item.evidence_id}":
            raise NotFound()

    async def upload(
        self,
        user_id: str,
        data: bytes,
        content_type: str,
        category: EvidenceCategory,
        *,
        title: str | None = None,
        idempotency_key: str | None = None,
        request_id: str | None = None,
    ) -> tuple[EvidenceItem, bool]:
        await validate_upload(data, content_type)
        digest_hex = sha256(data).hexdigest()
        eid = key_digest(f"vault:{idempotency_key}:{digest_hex}") if idempotency_key else uuid4().hex
        candidate = EvidenceItem(
            evidence_id=eid,
            user_id=user_id,
            category=category,
            title=title,
            content_type=content_type,
            size_bytes=len(data),
            sha256=digest_hex,
            storage_path=f"{user_prefix('evidence', user_id)}{eid}",
            retention_until=retention_date(self.settings, pakistan_today()),
        )
        if isinstance(self.store, BackendRightsStore):
            store = self.store
            created = False

            async def register(item: EvidenceItem) -> EvidenceItem:
                nonlocal created
                result, created = await store.put_evidence_item(
                    # Replayed stage metadata preserves timestamps, while the new form still
                    # determines the idempotency fingerprint.
                    item.model_copy(update={"category": candidate.category, "title": candidate.title}),
                    key=idempotency_key,
                    request_id=request_id,
                    require_consent=True,
                )
                return result

            diary = DiaryRepository(store.repo, enforce_wage_consent=True)
            replay = await store.replay_evidence_upload(candidate, key=idempotency_key)
            if replay is not None:
                return replay, False
            saved = await publish_artifact(
                diary,
                self.objects,
                "evidence",
                eid,
                candidate,
                data,
                content_type,
                register,
            )
            if saved.storage_path != candidate.storage_path:
                # The losing publication stays recorded in the existing artifact collector
                # until deletion can be retried, should object storage be unavailable here.
                try:
                    await self.objects.delete(candidate.storage_path)
                except RuntimeFailure:
                    pass
            return saved, created

        await self.objects.put(candidate.storage_path, data, content_type)
        saved, created = await self.store.put_evidence_item(candidate)
        if saved.storage_path != candidate.storage_path:
            await self.objects.delete(candidate.storage_path)
        return saved, created

    async def list(
        self,
        user_id: str,
        *,
        category: EvidenceCategory | None = None,
        limit: int = 100,
        after: str | None = None,
    ) -> list[EvidenceItem]:
        filters = {"category": category, "limit": limit}
        if after is not None and isinstance(self.store, BackendRightsStore):
            filters["after"] = after
        return await self.store.list_evidence_items(user_id, **filters)

    async def record_views(
        self,
        uid: str,
        items: list[EvidenceItem],
        *,
        request_id: str | None = None,
    ) -> list[EvidenceItem]:
        owned = []
        for item in items:
            self._validate_path(item, uid)
            owned.append(item.evidence_id)
        if isinstance(self.store, BackendRightsStore):
            return await self.store.record_evidence_views(uid, owned, request_id)
        return [await self.get(uid, eid, request_id=request_id) for eid in owned]

    async def get(self, user_id: str, evidence_id: str, *, request_id: str | None = None) -> EvidenceItem:
        return await self._access(user_id, evidence_id, "view_metadata", request_id=request_id)

    async def _access(
        self,
        uid: str,
        eid: str,
        action: str,
        *,
        request_id: str | None = None,
        require_consent: bool = False,
        new_extraction: bool = False,
    ) -> EvidenceItem:
        item = await self.store.get_evidence_item(uid, eid)
        if item is None or item.status != "active":
            raise NotFound()
        self._validate_path(item, uid)
        if action != "view_metadata":
            self.check_usable(item, new_extraction=new_extraction)
        access = evidence_access(uid, eid, action, request_id)
        if isinstance(self.store, BackendRightsStore):
            item = await self.store.record_evidence_access(access, require_consent=require_consent)
            self._validate_path(item, uid)
            if action != "view_metadata":
                self.check_usable(item, new_extraction=new_extraction)
        else:
            await self.store.add_evidence_access(access)
        return item

    @staticmethod
    def check_usable(item: EvidenceItem | None, *, new_extraction: bool = False) -> None:
        if item is None or item.status != "active" or item.scan_status == "infected":
            raise NotFound()
        if new_extraction and len(item.extraction_ids) >= MAX_EXTRACTIONS_PER_ITEM:
            raise Conflict()

    async def access_log(self, user_id: str, evidence_id: str, *, limit: int = 100) -> list[EvidenceAccess]:
        item = await self.store.get_evidence_item(user_id, evidence_id)
        if item is None or item.user_id != user_id:
            raise NotFound()
        return await self.store.list_evidence_access(user_id, evidence_id, limit=limit)

    def _mac(self, uid: str, eid: str, expiration: int) -> str:
        payload = f"evidence-download\0{uid}\0{eid}\0{expiration}".encode()
        return digest(self._key, payload, "sha256").hex()

    def _check_token(self, uid: str, eid: str, token: str) -> None:
        expiry, _, mac = token.partition(".")
        if len(expiry) > 12 or not expiry.isascii() or not expiry.isdecimal() or len(mac) != 64 or not mac.isascii():
            raise NotFound()
        expires_at = int(expiry)
        if not 0 < expires_at - utcnow().timestamp() <= URL_TTL.total_seconds():
            raise NotFound()
        if not compare_digest(mac, self._mac(uid, eid, expires_at)):
            raise NotFound()

    async def signed_url(self, user_id: str, evidence_id: str, *, request_id: str | None = None) -> tuple[str, int]:
        item = await self._access(user_id, evidence_id, "download_url", request_id=request_id)
        if isinstance(self.objects, GCSObjectStore):
            blob = self.objects.bucket.blob(item.storage_path)
            filename = f"evidence-{evidence_id}.{EXTENSIONS[item.content_type]}"
            try:
                url = await run_sync(
                    partial(
                        blob.generate_signed_url,
                        version="v4",
                        expiration=URL_TTL,
                        method="GET",
                        response_disposition=f'attachment; filename="{filename}"',
                        response_type="application/octet-stream",
                    ),
                    abandon_on_cancel=True,
                )
            except (AttributeError, GoogleAuthError, GoogleAPICallError, ValueError):
                # ADC without a signing key can use the same authenticated streaming route as local dev.
                pass
            else:
                return url, int(URL_TTL.total_seconds())
        expiration = int((utcnow() + URL_TTL).timestamp())
        token = f"{expiration}.{self._mac(user_id, evidence_id, expiration)}"
        return f"/api/v1/evidence/{evidence_id}/download?token={token}", int(URL_TTL.total_seconds())

    async def read_bytes(
        self,
        user_id: str,
        evidence_id: str,
        *,
        request_id: str | None = None,
        token: str | None = None,
        legacy_download: bool = False,
        analyse: bool = False,
        new_extraction: bool = False,
    ) -> tuple[EvidenceItem, bytes]:
        if not analyse:
            if token is not None:
                self._check_token(user_id, evidence_id, token)
            elif not legacy_download:
                raise NotFound()
        item = await self._access(
            user_id,
            evidence_id,
            "analyse" if analyse else "download",
            request_id=request_id,
            require_consent=analyse,
            new_extraction=new_extraction,
        )
        data = await self.objects.get(item.storage_path)
        if data is None or sha256(data).hexdigest() != item.sha256:
            raise NotFound()
        if analyse:
            await validate_upload(data, item.content_type)
        return item, data

    async def delete(self, user_id: str, evidence_id: str, *, request_id: str | None = None) -> None:
        item = await self.store.get_evidence_item(user_id, evidence_id)
        if item is None:
            raise NotFound()
        self._validate_path(item, user_id)
        if isinstance(self.store, BackendRightsStore):
            await self.store.soft_delete_evidence(user_id, evidence_id, request_id)
        elif item.status == "active":
            await self.store.update_evidence_item(item.model_copy(update={"status": "deleted", "deleted_at": utcnow()}))
            await self.store.add_evidence_access(evidence_access(user_id, evidence_id, "delete", request_id))
            await self.store.add_audit(audit_event(user_id, "evidence_deleted", "evidence", evidence_id, request_id))
        await self.objects.delete(item.storage_path)
        if isinstance(self.store, BackendRightsStore):
            try:
                await self.store.finish_evidence_delete(user_id, item)
            except RuntimeFailure:
                pass  # The scheduled cleanup is safe to repeat.

    async def get_extraction(self, user_id: str, extraction_id: str) -> EvidenceExtraction:
        extraction = await self.store.get_extraction(user_id, extraction_id)
        if extraction is None or extraction.user_id != user_id:
            raise NotFound()
        item = await self.store.get_evidence_item(user_id, extraction.evidence_id)
        if item is None or item.user_id != user_id:
            raise NotFound()
        self.check_usable(item)
        return extraction

    async def review(
        self,
        user_id: str,
        extraction_id: str,
        decisions: list[FieldReview],
    ) -> EvidenceExtraction:
        extraction = await self.get_extraction(user_id, extraction_id)
        if extraction.status == "failed" or not decisions:
            raise Conflict()
        fields = list(extraction.fields)
        seen = set()
        for decision in decisions:
            index = decision.field_index
            corrected = decision.corrected_value
            if index >= len(fields) or index in seen:
                raise InvalidRequest()
            seen.add(index)
            previous = fields[index]
            if decision.decision == "corrected":
                if corrected is None or not corrected.strip():
                    raise InvalidRequest()
            elif corrected is not None:
                raise InvalidRequest()
            if decision.decision == "confirmed" and (not previous.readable or not (previous.value or "").strip()):
                raise InvalidRequest()
            if previous.review != "proposed":
                if previous.review == decision.decision and previous.corrected_value == corrected:
                    continue
                raise Conflict()
            fields[index] = previous.model_copy(
                update={
                    "review": decision.decision,
                    "corrected_value": corrected,
                    "reviewed_at": utcnow(),
                }
            )
        status = "reviewed" if all(field.review != "proposed" for field in fields) else "proposed"
        updated = extraction.model_copy(update={"fields": fields, "status": status})
        if updated != extraction:
            if isinstance(self.store, BackendRightsStore):
                await self.store.save_extraction(updated, previous=extraction, require_consent=True)
            else:
                await self.store.put_extraction(updated)
        return updated
