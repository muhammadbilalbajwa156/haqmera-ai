"""Process-local token bucket keyed by verified user ID."""

from asyncio import Lock as AsyncLock
from collections import OrderedDict
from collections.abc import Callable
from math import ceil
from threading import Lock
from time import monotonic
from weakref import WeakValueDictionary

from haqmera.runtime.errors import RateLimited


class TokenBucketLimiter:
    def __init__(self, per_minute: int, *, clock: Callable[[], float] = monotonic, max_users: int = 100_000) -> None:
        self.capacity = per_minute
        self.refill = per_minute / 60
        self.clock = clock
        self.max_users = max_users
        self.buckets: OrderedDict[str, tuple[float, float]] = OrderedDict()
        self.lock = Lock()

    def check(self, user_id: str) -> None:
        with self.lock:
            now = self.clock()
            while self.buckets:
                _, (_, oldest) = next(iter(self.buckets.items()))
                if now - oldest < 60:
                    break
                self.buckets.popitem(last=False)
            if user_id not in self.buckets and len(self.buckets) >= self.max_users:
                oldest = next(iter(self.buckets.values()))[1]
                raise RateLimited(max(1, ceil(60 - (now - oldest))))
            tokens, last = self.buckets.pop(user_id, (self.capacity, now))
            tokens = min(self.capacity, tokens + (now - last) * self.refill)
            if tokens < 1:
                self.buckets[user_id] = (tokens, now)
                raise RateLimited(max(1, ceil((1 - tokens) / self.refill)))
            self.buckets[user_id] = (tokens - 1, now)


class FirestoreWindowLimiter:
    """Shared fixed-window permits with optimistic Firestore preconditions."""

    def __init__(
        self,
        client: object,
        per_minute: int,
        *,
        clock: Callable[[], float] | None = None,
        window_seconds: int = 60,
        offset_seconds: int = 0,
        namespace: str = "",
    ) -> None:
        from time import time

        self.client = client
        self.limit = per_minute
        self.clock = clock or time
        self.window_seconds = window_seconds
        self.offset_seconds = offset_seconds
        self.namespace = namespace
        self._locks: WeakValueDictionary[str, AsyncLock] = WeakValueDictionary()

    async def check(self, user_id: str, *, fail_closed: bool = False) -> None:
        from datetime import UTC, datetime, timedelta
        from hashlib import sha256

        from google.api_core import exceptions as gexc

        from haqmera.runtime.errors import Unavailable

        size = self.window_seconds
        window = int((self.clock() + self.offset_seconds) // size)
        prefix = f"{self.namespace}_" if self.namespace else ""
        key = f"{prefix}{sha256(user_id.encode()).hexdigest()[:32]}_{window}"
        ref = self.client.collection("rate_limits").document(key)  # type: ignore[attr-defined]
        expires = datetime.now(UTC) + timedelta(seconds=size + 240)
        lock = self._locks.get(key)
        if lock is None:
            lock = AsyncLock()
            self._locks[key] = lock
        try:
            async with lock:
                for _ in range(64):
                    snapshot = await ref.get()
                    count = int((snapshot.to_dict() or {}).get("count", 0))
                    if count >= self.limit:
                        raise RateLimited(max(1, ceil((window + 1) * size - self.offset_seconds - self.clock())))
                    try:
                        if snapshot.exists:
                            option = self.client.write_option(last_update_time=snapshot.update_time)
                            await ref.update({"count": count + 1}, option=option)
                        else:
                            await ref.create({"count": 1, "expire_at": expires})
                    except (gexc.AlreadyExists, gexc.FailedPrecondition):
                        continue
                    return
                # An unresolved concurrent burst cannot acquire an extra permit.
                raise RateLimited(1)
        except (gexc.GoogleAPICallError, gexc.RetryError, TimeoutError, ValueError):
            if fail_closed:
                raise Unavailable() from None


KARACHI_OFFSET_SECONDS = 5 * 3600  # Pakistan Standard Time, no daylight saving


class DailyQuota:
    """Generous per-user daily cap on paid work, resetting at Pakistan midnight.

    Shared through Firestore in production (fail-closed, like the paid per-minute limits); process-local otherwise.
    """

    DAY = 86_400

    def __init__(
        self, per_day: int, *, client: object | None = None, namespace: str, clock: Callable[[], float] | None = None
    ) -> None:
        from time import time

        self.per_day = per_day
        self.clock = clock or time
        self.namespace = namespace
        self._shared = (
            FirestoreWindowLimiter(
                client,
                per_day,
                clock=self.clock,
                window_seconds=self.DAY,
                offset_seconds=KARACHI_OFFSET_SECONDS,
                namespace=namespace,
            )
            if client is not None
            else None
        )
        self._local: OrderedDict[str, int] = OrderedDict()
        self._lock = Lock()

    async def check(self, user_id: str) -> None:
        if self._shared is not None:
            await self._shared.check(user_id, fail_closed=True)
            return
        now = self.clock() + KARACHI_OFFSET_SECONDS
        day = int(now // self.DAY)
        key = f"{day}:{user_id}"
        with self._lock:
            while self._local and not next(iter(self._local)).startswith(f"{day}:"):
                self._local.popitem(last=False)
            used = self._local.get(key, 0)
            if used >= self.per_day:
                raise RateLimited(max(1, ceil((day + 1) * self.DAY - now)))
            self._local[key] = used + 1
