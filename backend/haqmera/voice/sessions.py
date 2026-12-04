"""Voice lifecycle and atomic request reservations in the existing owned session document."""

from collections import OrderedDict
from collections.abc import Callable
from datetime import datetime, timedelta
from hashlib import sha256
from json import dumps
from time import monotonic
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

from haqmera.core.interfaces import Repository
from haqmera.runtime.errors import BudgetExceeded, Conflict, IdempotencyConflict, NotFound, Unavailable
from haqmera.schemas.common import Language, StrictModel, utcnow
from haqmera.voice.settings import VoiceSettings
from haqmera.voice.usage import SessionUsage, SpeechUsage

_KEY = "phase6_voice"


class SessionExpired(NotFound):
    message = "This voice session has expired or ended. Start a new session."


class ReplayUnavailable(Conflict):
    message = "The original reply is temporarily unavailable. Resume the session to check its latest confirmation."


class Receipt(StrictModel):
    fingerprint: str
    attempt: str | None = None
    lease_until: datetime | None = None
    reserved: float = 0
    completed: bool = False


class VoiceSession(StrictModel):
    session_id: str
    language: Language
    created_at: datetime
    expires_at: datetime
    ended: bool = False
    reply_id: str | None = None
    interrupted: bool = False
    pending_id: str | None = None
    pending_requires_job: bool = False
    pending_job_binding: str | None = None
    pending_review_flags: list[str] = Field(default_factory=list)
    # Replays of resolved approvals remain bound to this session even after its current proposal advances.
    decisions: dict[str, bool] = Field(default_factory=dict)
    receipts: dict[str, Receipt] = Field(default_factory=dict)
    cost_committed_usd: float = 0
    usage: SessionUsage = Field(default_factory=SessionUsage)


class SessionView(StrictModel):
    session_id: str
    language: Language
    created_at: datetime
    expires_at: datetime
    ended: bool
    reply_id: str | None
    interrupted: bool
    pending_confirmation_id: str | None
    pending_requires_job: bool
    usage: SessionUsage
    limits: dict[str, int | float]


def digest(*parts: Any) -> str:
    return sha256(dumps(parts, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


class SessionStore:
    def __init__(self, repo: Repository, settings: VoiceSettings) -> None:
        self.repo = repo
        self.settings = settings

    @staticmethod
    def _read(data: dict | None, *, allow_closed: bool = False) -> VoiceSession:
        if data is None or _KEY not in data:
            raise NotFound()
        session = VoiceSession.model_validate(data[_KEY])
        if not allow_closed and (session.ended or session.expires_at <= utcnow()):
            raise SessionExpired()
        return session

    async def create(self, uid: str, language: Language) -> VoiceSession:
        now = utcnow()
        value = VoiceSession(
            session_id=uuid4().hex,
            language=language,
            created_at=now,
            expires_at=now + timedelta(seconds=self.settings.session_ttl_seconds),
        )
        await self.repo.save_session(
            uid,
            value.session_id,
            {
                "created_at": now.isoformat(),
                "updated_at": now.isoformat(),
                _KEY: value.model_dump(mode="json"),
            },
        )
        return value

    async def get(self, uid: str, session_id: str) -> VoiceSession:
        return self._read(await self.repo.get_session(uid, session_id))

    async def update(
        self,
        uid: str,
        session_id: str,
        change: Callable[[VoiceSession], None],
        *,
        allow_closed: bool = False,
    ) -> VoiceSession:
        # Both shipped adapters expose atomic session update. A replacement adapter must provide it too.
        mutate = getattr(self.repo, "update_session", None)
        if mutate is None:
            raise Unavailable()
        updated = None

        def apply(data: dict) -> dict:
            nonlocal updated
            updated = self._read(data, allow_closed=allow_closed)
            change(updated)
            return {**data, _KEY: updated.model_dump(mode="json")}

        await mutate(uid, session_id, apply)
        if updated is None:
            raise NotFound()
        return updated

    def view(self, session: VoiceSession) -> SessionView:
        pending_id = session.pending_id if session.pending_id not in session.decisions else None
        return SessionView(
            **session.model_dump(
                include={
                    "session_id",
                    "language",
                    "created_at",
                    "expires_at",
                    "ended",
                    "reply_id",
                    "interrupted",
                    "usage",
                }
            ),
            pending_confirmation_id=pending_id,
            pending_requires_job=pending_id is not None and session.pending_requires_job,
            limits={
                "audio_bytes": self.settings.max_audio_bytes,
                "audio_seconds": self.settings.max_audio_seconds,
                "operations": self.settings.max_operations,
                "cost_usd": self.settings.session_cost_limit_usd,
            },
        )

    async def begin(
        self,
        uid: str,
        session_id: str,
        key: str,
        fingerprint: str,
        *,
        lease_seconds: float,
        upper_cost: float,
        minimum_cost: float = 0,
        turn_id: str | None = None,
        validate: Callable[[VoiceSession], None] | None = None,
        allow_final_approval: bool = False,
    ) -> tuple[str | None, float]:
        attempt = uuid4().hex

        def change(session: VoiceSession) -> None:
            now = utcnow()
            receipt = session.receipts.get(key)
            if receipt is not None:
                if receipt.fingerprint != fingerprint:
                    raise IdempotencyConflict()
                if receipt.completed:
                    return
            elif len(session.receipts) >= self.settings.max_operations + int(allow_final_approval):
                raise BudgetExceeded()
            if validate is not None:
                validate(session)
            # Serialize actual assistant turns, and keep speech calls bounded across replicas.
            for other in session.receipts.values():
                if other.attempt is not None and other.lease_until is not None:
                    if other.lease_until > now:
                        raise Conflict()
                    # A dead process may already have dispatched the request. Keep the reservation charged.
                    session.cost_committed_usd += other.reserved
                    session.usage.unpriced_calls += 1
                    other.attempt, other.lease_until, other.reserved = None, None, 0
            if turn_id is not None:
                session.reply_id = turn_id
                session.interrupted = False
            remaining = max(0, self.settings.session_cost_limit_usd - session.cost_committed_usd)
            if minimum_cost > remaining:
                raise BudgetExceeded()
            session.receipts[key] = Receipt(
                fingerprint=fingerprint,
                attempt=attempt,
                lease_until=now + timedelta(seconds=lease_seconds + 5),
                reserved=min(upper_cost, remaining),
            )

        session = await self.update(uid, session_id, change)
        receipt = session.receipts[key]
        return receipt.attempt, receipt.reserved

    async def finish(
        self,
        uid: str,
        session_id: str,
        key: str,
        attempt: str,
        *,
        completed: bool,
        actual_cost: float | None,
        speech: SpeechUsage | None = None,
        speech_cost_in_execution: bool = False,
        execution: dict | None = None,
        apply: Callable[[VoiceSession], None] | None = None,
    ) -> VoiceSession:
        def change(session: VoiceSession) -> None:
            receipt = session.receipts.get(key)
            if receipt is None or receipt.attempt != attempt:
                raise Conflict()
            session.cost_committed_usd += actual_cost if actual_cost is not None else receipt.reserved
            if speech is not None:
                session.usage.add_speech(speech, cost_in_execution=speech_cost_in_execution)
            if execution is not None:
                session.usage.add_execution(execution)
            receipt.attempt, receipt.lease_until, receipt.reserved = None, None, 0
            receipt.completed = completed
            if apply is not None and not session.ended:
                apply(session)

        return await self.update(uid, session_id, change, allow_closed=True)


class ResponseCache:
    """Keep private playback and short retries in memory, keyed by both owner and session."""

    def __init__(self, max_entries: int = 96, ttl_seconds: int = 120) -> None:
        self._entries: OrderedDict[tuple[str, str, str], tuple[float, BaseModel]] = OrderedDict()
        self._max_entries = max_entries
        self._ttl = ttl_seconds

    def put(self, uid: str, session_id: str, key: str, value: BaseModel) -> None:
        self._expire()
        entry = (uid, session_id, key)
        self._entries[entry] = (monotonic() + self._ttl, value)
        self._entries.move_to_end(entry)
        if len(self._entries) > self._max_entries:
            self._entries.popitem(last=False)

    def _expire(self) -> None:
        now = monotonic()
        while self._entries and next(iter(self._entries.values()))[0] <= now:
            self._entries.popitem(last=False)

    def get(self, uid: str, session_id: str, key: str) -> BaseModel | None:
        self._expire()
        cached = self._entries.get((uid, session_id, key))
        return cached[1] if cached else None

    def clear(self, uid: str, session_id: str) -> None:
        for key in list(self._entries):
            if key[:2] == (uid, session_id):
                self._entries.pop(key)
