"""One bounded Discovery Engine request through server-side ADC."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from functools import lru_cache
from threading import Lock

import google.auth
import httpx
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request

_MAX_RESPONSE_BYTES = 1024 * 1024
_AUTH_LOCK = Lock()


class SearchUnavailable(Exception):
    def __init__(self, *, attempted: bool, status: int | None = None):
        self.attempted = attempted
        self.status = status


class _AuthRequest(Request):
    def __call__(self, url, method="GET", body=None, headers=None, timeout=None, **kwargs):
        return super().__call__(url, method, body, headers, 3, **kwargs)


@lru_cache(maxsize=1)
def _adc():
    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    return credentials


def _auth_headers(url: str) -> dict[str, str]:
    with _AUTH_LOCK:
        headers = {}
        _adc().before_request(_AuthRequest(), "POST", url, headers)
    return headers


class DiscoverySearch:
    def __init__(
        self, client: httpx.AsyncClient, url: str, credentials: Callable[[], Awaitable[dict[str, str]]] | None = None
    ):
        self.client = client
        self.url = url
        self.credentials = credentials

    async def search(self, terms: str) -> dict:
        try:
            headers = await self.credentials() if self.credentials else await asyncio.to_thread(_auth_headers, self.url)
        except (GoogleAuthError, OSError) as exc:
            raise SearchUnavailable(attempted=False) from exc
        body = {
            "query": terms,
            "languageCode": "en",
            "pageSize": 8,
            "contentSearchSpec": {"searchResultMode": "CHUNKS"},
            "spellCorrectionSpec": {"mode": "SUGGESTION_ONLY"},
            "queryExpansionSpec": {"condition": "DISABLED"},
        }
        try:
            async with self.client.stream("POST", self.url, headers=headers, json=body) as response:
                if not response.is_success:
                    raise SearchUnavailable(attempted=True, status=response.status_code)
                raw = bytearray()
                async for block in response.aiter_bytes():
                    if len(raw) + len(block) > _MAX_RESPONSE_BYTES:
                        raise SearchUnavailable(attempted=True, status=response.status_code)
                    raw.extend(block)
                data = json.loads(raw)
                if not isinstance(data, dict) or ("results" in data and not isinstance(data["results"], list)):
                    raise ValueError("Invalid search response")
                return data
        except (httpx.HTTPError, ValueError) as exc:
            raise SearchUnavailable(attempted=True) from exc
