"""Replay the complete original confirmation response across requests and instances."""

import asyncio
from hashlib import sha256
from typing import Any, Protocol

from haqmera.runtime.errors import Conflict, IdempotencyConflict, InvalidRequest
from haqmera.schemas.envelope import AgentConfirmRequest
from haqmera.storage.records import key_digest


class ReplayStore(Protocol):
    async def get_replay(self, user_id: str, key: str) -> dict[str, Any] | None: ...
    async def claim_replay(self, user_id: str, key: str, fingerprint: str) -> bool: ...
    async def release_replay(self, user_id: str, key: str, fingerprint: str) -> None: ...
    async def finish_replay(self, user_id: str, key: str, fingerprint: str, response: dict[str, Any]) -> None: ...


def validate_key(value: str) -> str:
    if not 1 <= len(value) <= 128 or not value.isascii() or not all(33 <= ord(char) <= 126 for char in value):
        raise InvalidRequest()
    if value.startswith("confirmation:"):
        raise InvalidRequest()
    return value


def confirmation_fingerprint(request: AgentConfirmRequest) -> str:
    return sha256(request.model_dump_json().encode()).hexdigest()


async def replay_or_claim(store: ReplayStore, user_id: str, key: str, fingerprint: str) -> dict[str, Any] | None:
    digest = key_digest(key)
    if await store.claim_replay(user_id, digest, fingerprint):
        return None
    # Give an in-flight call time to cache its response or release the claim.
    for delay in (0.05, 0.1, 0.2, 0.4, 0.8, 0):
        existing = await store.get_replay(user_id, digest)
        if existing is None:
            raise Conflict()
        if existing["fingerprint"] != fingerprint:
            raise IdempotencyConflict()
        if "response" in existing:
            return existing["response"]
        if await store.claim_replay(user_id, digest, fingerprint):
            return None
        if delay:
            await asyncio.sleep(delay)
    raise Conflict()
