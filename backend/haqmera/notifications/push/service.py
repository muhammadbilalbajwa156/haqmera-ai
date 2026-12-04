"""Deliver newly created Phase 3 notices without sending their content to FCM."""

from collections.abc import Awaitable, Callable
from datetime import datetime, time, timedelta
from typing import Annotated, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from google.cloud.firestore_v1 import FieldFilter
from pydantic import Field, SecretStr, StrictStr, field_validator, model_validator

from haqmera.assistant import preferences
from haqmera.automation.copy3 import render_notification
from haqmera.core.interfaces import Repository
from haqmera.core.localization import Locale
from haqmera.runtime.errors import Conflict, NotFound, Unavailable
from haqmera.schemas.common import Language, StrictModel, utcnow
from haqmera.schemas.diary import Notification
from haqmera.storage.diary import DiaryRepository, _Transaction
from haqmera.storage.firestore import FirestoreRepository, storage_errors
from haqmera.storage.local import LocalDevRepository
from haqmera.storage.records import key_digest
from haqmera.voice.tts import Speakable, speakable

from .fcm import Delivery, Destination
from .settings import PushSettings

_DEVICES = "push_devices"
_MAX_DEVICES = 5
_RECEIPT_LIMIT = 256
_PAKISTAN = ZoneInfo("Asia/Karachi")
DeviceId = Annotated[StrictStr, Field(min_length=8, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")]
NoticeId = Annotated[StrictStr, Field(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$")]
_COPY = {
    Language.URDU: ("حق میرا", "نئی اطلاع دیکھنے کے لیے ایپ کھولیں۔"),
    Language.PUNJABI: ("حق میرا", "نویں اطلاع ویکھن لئی ایپ کھولو۔"),
    Language.ENGLISH: ("HaqMera", "Open the app for a new update."),
}


class RegisterDevice(StrictModel):
    device_id: DeviceId
    token: SecretStr | None = Field(default=None, min_length=20, max_length=4096)
    fid: SecretStr | None = Field(default=None, min_length=20, max_length=128)
    opt_in: bool
    quiet_start: time = time(22)
    quiet_end: time = time(7)

    @field_validator("token", "fid", mode="before")
    @classmethod
    def valid_token(cls, value: object) -> object:
        if value is None:
            return None
        token = value.get_secret_value() if isinstance(value, SecretStr) else value
        if (
            not isinstance(token, str)
            or not token.isascii()
            or not token.isprintable()
            or any(char.isspace() for char in token)
        ):
            raise ValueError("Invalid device registration.")
        return value

    @model_validator(mode="after")
    def single_destination(self) -> "RegisterDevice":
        if (self.fid is not None) == (self.token is not None):
            raise ValueError("Provide one FCM registration.")
        return self

    @property
    def destination(self) -> Destination:
        if self.fid is not None:
            return Destination("fid", self.fid)
        assert self.token is not None
        return Destination("token", self.token)

    @field_validator("quiet_start", "quiet_end")
    @classmethod
    def wall_clock(cls, value: time) -> time:
        if value.tzinfo is not None or value.second or value.microsecond:
            raise ValueError("Use a local time with hour and minute.")
        return value


class RemoveDevice(StrictModel):
    device_id: DeviceId


class Device(StrictModel):
    device_id: DeviceId
    token: SecretStr
    target_kind: Literal["fid", "token"] = "token"
    quiet_start: time
    quiet_end: time
    generation: str
    since: float
    receipts: dict[str, float] = Field(default_factory=dict)

    def document(self) -> dict:
        return {**self.model_dump(mode="json"), "token": self.token.get_secret_value()}

    @property
    def destination(self) -> Destination:
        return Destination(self.target_kind, self.token)

    def is_quiet(self, at: datetime) -> bool:
        local = at.astimezone(_PAKISTAN).time()
        if self.quiet_start == self.quiet_end:
            return False
        if self.quiet_start < self.quiet_end:
            return self.quiet_start <= local < self.quiet_end
        return local >= self.quiet_start or local < self.quiet_end


class PushCounts(StrictModel):
    scanned: int = 0
    accepted: int = 0
    rejected: int = 0
    unknown: int = 0
    unregistered: int = 0
    validate_only: bool = True


class OpenedNotice(StrictModel):
    notification_id: NoticeId
    language: Language
    title: str
    body: str
    speakable: Speakable


class PushService:
    def __init__(self, repo: Repository, settings: PushSettings, *, clock: Callable[[], datetime] = utcnow):
        self.repo = repo
        self.db = DiaryRepository(repo)
        self.settings = settings
        self.clock = clock

    async def register(self, uid: str, body: RegisterDevice) -> None:
        if not body.opt_in:
            await self.remove(uid, body.device_id)
            return

        async def register(tx: _Transaction) -> None:
            rows = await tx.list(_DEVICES)
            existing = next((Device.model_validate(row) for row in rows if row["device_id"] == body.device_id), None)
            if existing is None and len(rows) >= _MAX_DEVICES:
                raise Conflict()
            target = body.destination
            if any(
                row["device_id"] != body.device_id and row["token"] == target.value.get_secret_value() for row in rows
            ):
                raise Conflict()
            device = Device(
                device_id=body.device_id,
                token=target.value,
                target_kind=target.kind,
                quiet_start=(
                    existing.quiet_start
                    if existing and "quiet_start" not in body.model_fields_set
                    else body.quiet_start
                ),
                quiet_end=(
                    existing.quiet_end if existing and "quiet_end" not in body.model_fields_set else body.quiet_end
                ),
                generation=(existing.generation if existing and existing.destination == target else uuid4().hex),
                since=existing.since if existing else self.clock().timestamp(),
                receipts=existing.receipts if existing else {},
            )
            tx.write(_DEVICES, device.device_id, device.document())

        await self.db._atomic(uid, register)

    async def remove(self, uid: str, device_id: str, *, generation: str | None = None) -> None:
        async def remove(tx: _Transaction) -> None:
            if generation:
                current = await tx.read(_DEVICES, device_id)
                if not current or current["generation"] != generation:
                    return
            tx.delete(_DEVICES, device_id)

        await self.db._atomic(uid, remove)

    async def open_notice(self, uid: str, notice_id: str) -> OpenedNotice:
        async def find(tx: _Transaction) -> Notification:
            raw = await tx.find("notifications", "notification_id", notice_id)
            if not raw or raw.get("user_id") != uid:
                raise NotFound()
            return Notification.model_validate(raw)

        notice = await self.db._atomic(uid, find)
        prefs = await preferences.get_preferences(self.repo, uid)
        copy = render_notification(notice, Locale(prefs.language, prefs.script))
        return OpenedNotice(
            notification_id=notice.notification_id,
            language=prefs.language,
            **copy,
            speakable=Speakable() if prefs.quiet_mode else speakable(f"{copy['title']}. {copy['body']}"),
        )

    @storage_errors
    async def _candidates(self, cutoff: datetime) -> list[Notification]:
        if isinstance(self.repo, FirestoreRepository):
            query = (
                self.repo.client.collection_group("notifications")
                .where(filter=FieldFilter("created_at", ">=", cutoff))
                .order_by("created_at", direction="DESCENDING")
                .limit(self.settings.scan_limit)
            )
            notices = []
            async for snap in query.stream():
                notice = Notification.model_validate(snap.to_dict())
                owner = snap.reference.parent.parent
                if owner and owner.parent.id == "users" and owner.id == notice.user_id and not notice.read:
                    notices.append(notice)
            return notices
        if isinstance(self.repo, LocalDevRepository):
            async with self.repo._lock:
                notices = [
                    Notification.model_validate(record)
                    for uid, account in self.repo._users.items()
                    for record in account.get("notifications", {}).values()
                    if record.get("user_id") == uid and not record.get("read")
                ]
            return sorted(
                (notice for notice in notices if notice.created_at >= cutoff),
                key=lambda notice: notice.created_at,
                reverse=True,
            )[: self.settings.scan_limit]
        raise Unavailable()

    async def _device_ids(self, uid: str) -> list[str]:
        async def list_devices(tx: _Transaction) -> list[str]:
            return [Device.model_validate(row).device_id for row in await tx.list(_DEVICES)]

        return await self.db._atomic(uid, list_devices)

    async def _claim(self, notice: Notification, device_id: str, cutoff: datetime) -> Device | None:
        async def claim(tx: _Transaction) -> Device | None:
            raw = await tx.read(_DEVICES, device_id)
            prefs = await tx.read("preferences", preferences.DOC)
            if raw is None or (prefs and prefs.get("quiet_mode")):
                return None
            current = await tx.read("notifications", key_digest(notice.delivery_key))
            if (
                current is None
                or current.get("read")
                or (current.get("user_id"), current.get("notification_id")) != (notice.user_id, notice.notification_id)
            ):
                return None
            device = Device.model_validate(raw)
            now = self.clock()
            if device.is_quiet(now) or notice.created_at.timestamp() < device.since:
                return None
            receipts = {key: stamp for key, stamp in device.receipts.items() if stamp >= cutoff.timestamp()}
            if notice.notification_id in receipts or len(receipts) >= _RECEIPT_LIMIT:
                return None
            if not self.settings.validate_only:
                receipts[notice.notification_id] = notice.created_at.timestamp()
                device.receipts = receipts
                tx.write(_DEVICES, device_id, device.document())
            return device

        return await self.db._atomic(notice.user_id, claim)

    async def run(self, send: Callable[[Destination, str, str, str], Awaitable[Delivery]]) -> PushCounts:
        counts = PushCounts(validate_only=self.settings.validate_only)
        cutoff = self.clock() - timedelta(hours=self.settings.max_age_hours)
        device_ids: dict[str, list[str]] = {}
        languages: dict[str, Language] = {}
        attempted = 0
        for notice in await self._candidates(cutoff):
            counts.scanned += 1
            uid = notice.user_id
            try:
                if uid not in device_ids:
                    device_ids[uid] = await self._device_ids(uid)
                    if device_ids[uid]:
                        languages[uid] = (await preferences.get_preferences(self.repo, uid)).language
                for device_id in device_ids[uid]:
                    device = await self._claim(notice, device_id, cutoff)
                    if device is None:
                        continue
                    title, body = _COPY[languages[uid]]
                    result = await send(device.destination, title, body, notice.notification_id)
                    setattr(counts, result.value, getattr(counts, result.value) + 1)
                    if result == Delivery.UNREGISTERED and not self.settings.validate_only:
                        await self.remove(uid, device_id, generation=device.generation)
                    attempted += 1
                    if attempted >= self.settings.max_sends:
                        return counts
            except NotFound:
                continue
        return counts
