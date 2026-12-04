"""Server-only FCM HTTP v1 transport. Exceptions and tokens stay out of logs."""

import asyncio
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

import google.auth
import httpx
from anyio.to_thread import run_sync
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request
from pydantic import SecretStr

_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"


class Delivery(StrEnum):
    ACCEPTED = "accepted"
    UNREGISTERED = "unregistered"
    REJECTED = "rejected"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Destination:
    kind: Literal["fid", "token"]
    value: SecretStr


class FCM:
    def __init__(self, project: str, client: httpx.AsyncClient, *, validate_only: bool = True):
        self.url = f"https://fcm.googleapis.com/v1/projects/{project}/messages:send"
        self.client = client
        self.validate_only = validate_only
        self.credentials = None
        self._lock = asyncio.Lock()

    def _refresh(self) -> str:
        if self.credentials is None:
            self.credentials, _ = google.auth.default(scopes=[_SCOPE])
        if not self.credentials.valid:
            request = Request()
            self.credentials.refresh(lambda *a, **kw: request(*a, **{**kw, "timeout": 4}))
        return self.credentials.token

    async def send(self, target: Destination, title: str, body: str, notice_id: str) -> Delivery:
        try:
            async with self._lock:
                access_token = await run_sync(self._refresh, abandon_on_cancel=True)
        except (GoogleAuthError, ValueError, OSError):
            return Delivery.REJECTED
        try:
            response = await self.client.post(
                self.url,
                headers={"Authorization": f"Bearer {access_token}"},
                json={
                    "validate_only": self.validate_only,
                    "message": {
                        target.kind: target.value.get_secret_value(),
                        "data": {"kind": "haqmera_update", "notice_id": notice_id},
                        "webpush": {
                            "headers": {"TTL": "60"},
                            "notification": {"title": title, "body": body, "tag": "haqmera-update"},
                        },
                    },
                },
            )
        except (httpx.TransportError, TimeoutError):
            return Delivery.UNKNOWN
        if response.status_code == 200:
            return Delivery.ACCEPTED
        if response.status_code == 404:
            try:
                detail = response.json().get("error", {}).get("details", [])
                if any(
                    item.get("@type") == "type.googleapis.com/google.firebase.fcm.v1.FcmError"
                    and item.get("errorCode") == "UNREGISTERED"
                    for item in detail
                ):
                    return Delivery.UNREGISTERED
            except (ValueError, TypeError, AttributeError):
                return Delivery.UNKNOWN
        return Delivery.REJECTED if response.status_code < 500 else Delivery.UNKNOWN
