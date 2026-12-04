"""Generous per-user daily caps on paid work, resetting at Pakistan midnight."""

import pytest

from haqmera.runtime.errors import RateLimited
from haqmera.runtime.rate_limit import KARACHI_OFFSET_SECONDS, DailyQuota
from haqmera.security.auth import PAID_PATHS

# 2026-12-02 23:59:00 PKT expressed as a UNIX timestamp (UTC+5).
NEAR_MIDNIGHT = 1796237940.0


async def test_daily_quota_caps_each_worker_separately_and_reports_time_to_midnight() -> None:
    now = [NEAR_MIDNIGHT]
    quota = DailyQuota(3, namespace="test", clock=lambda: now[0])
    for _ in range(3):
        await quota.check("worker-a")
    with pytest.raises(RateLimited) as blocked:
        await quota.check("worker-a")
    assert 1 <= blocked.value.retry_after_seconds <= 60  # resets at Pakistan midnight, one minute away
    await quota.check("worker-b")  # another worker is unaffected


async def test_daily_quota_resets_at_pakistan_midnight() -> None:
    now = [NEAR_MIDNIGHT]
    quota = DailyQuota(1, namespace="test", clock=lambda: now[0])
    await quota.check("worker")
    with pytest.raises(RateLimited):
        await quota.check("worker")
    now[0] += 61  # 00:00:01 PKT next day
    assert int((now[0] + KARACHI_OFFSET_SECONDS) // 86400) > int((NEAR_MIDNIGHT + KARACHI_OFFSET_SECONDS) // 86400)
    await quota.check("worker")


def test_paid_routes_are_the_model_and_provider_routes() -> None:
    assert {"/api/v1/agent/message", "/api/v1/rights/ask", "/api/v1/evidence/analyse"} <= PAID_PATHS
    assert "/api/v1/diary/records" not in PAID_PATHS  # free reads/writes never count
