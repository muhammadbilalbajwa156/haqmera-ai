"""Scheduler-only maintenance entry point."""

import asyncio
from datetime import timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request

from haqmera.api.artifacts import collect_artifacts
from haqmera.api.errors import API_ERROR_RESPONSES
from haqmera.api.phase3_common import diary_store, integration
from haqmera.api.push import dispatch_push
from haqmera.api.routes import ok, services
from haqmera.assistant.account import deletion_due, resume_account_deletion
from haqmera.notifications.push.settings import push_settings
from haqmera.runtime.errors import RuntimeFailure
from haqmera.schemas.common import ApiResponse, StrictModel, utcnow
from haqmera.security.scheduler_auth import require_scheduler
from haqmera.storage.monitoring_schedule import backfill_monitoring_deadlines

router = APIRouter(responses=API_ERROR_RESPONSES)


class JobResult(StrictModel):
    reminders: dict[str, int]
    monitored_users: int
    monitoring_failed: int


@router.post(
    "/internal/jobs/run-due",
    response_model=ApiResponse[JobResult],
    dependencies=[Depends(require_scheduler)],
)
async def run_due(request: Request, limit: Annotated[int, Query(ge=1, le=200)] = 50) -> ApiResponse[JobResult]:
    run_due_reminders = integration("haqmera.automation.reminders", "run_due_reminders")
    run_monitoring = integration("haqmera.monitoring.service", "run_monitoring")
    store = diary_store(request)
    now = utcnow()
    svc = services(request)
    remaining = request.state.deadline - asyncio.get_running_loop().time()
    try:
        async with asyncio.timeout(max(0, remaining / 4)):
            for uid in await store.repo.list_due_account_deletions(now, limit=limit):
                if uid in svc.settings.protected_demo_uids:
                    continue
                try:
                    async with svc.object_lock(uid):
                        job = await store.repo.get_account_deletion(uid)
                        if job is None or not deletion_due(job, now):
                            continue
                        retry = {**job, "cleanup_after": now + timedelta(minutes=1)}
                        if not await store.repo.replace_account_deletion(uid, job, retry):
                            continue
                        firebase = svc.firebase if svc.settings.auth_mode == "firebase" else None
                        await resume_account_deletion(store.repo, svc.objects, uid, firebase, scheduled=True)
                except RuntimeFailure:
                    continue
    except (RuntimeFailure, TimeoutError):
        pass  # The fenced account stays scheduled if storage or the request deadline interrupts a phase.
    remaining = request.state.deadline - asyncio.get_running_loop().time()
    try:
        async with asyncio.timeout(max(0, remaining / 4)):
            await backfill_monitoring_deadlines(store, now, limit=min(limit, 20))
    except (RuntimeFailure, TimeoutError):
        pass  # New deadlines are still processed while migration retries.
    due = await store.list_due_reminders(now, limit=limit)
    targets: dict[str, set[str] | None] = {}
    for reminder in due:
        if reminder.employment_id is None:
            targets[reminder.user_id] = None
        elif reminder.user_id not in targets:
            targets[reminder.user_id] = {reminder.employment_id}
        elif (jobs := targets[reminder.user_id]) is not None:
            jobs.add(reminder.employment_id)
    due_jobs: dict[str, set[str]] = {}
    for uid, job in await store.list_due_monitoring(now, limit=limit):
        due_jobs.setdefault(uid, set()).add(job)
    semaphore = asyncio.Semaphore(8)
    remaining = request.state.deadline - asyncio.get_running_loop().time()
    monitor_deadline = asyncio.get_running_loop().time() + max(0, remaining / 2)

    async def reconcile(user_id: str, jobs: set[str] | None) -> bool | None:
        try:
            async with asyncio.timeout_at(monitor_deadline), semaphore:
                leases = {}
                for job in due_jobs.get(user_id, ()):
                    if lease := await store.claim_monitoring(user_id, job, now):
                        leases[job] = lease
                if user_id not in targets:
                    if not leases:
                        return None
                    jobs = set(leases)
                elif jobs is not None:
                    jobs = jobs | leases.keys()
                await run_monitoring(
                    store,
                    store.repo,
                    user_id,
                    trigger="scheduled",
                    employment_ids=jobs,
                    today=now.astimezone(ZoneInfo("Asia/Karachi")).date(),
                )
                for job, lease in leases.items():
                    await store.finish_monitoring(user_id, job, lease, now)
        except Exception:
            return False
        return True

    # Refresh findings before evaluating notification relevance.
    reconciled = await asyncio.gather(*(reconcile(uid, targets.get(uid)) for uid in targets.keys() | due_jobs.keys()))
    counts = await run_due_reminders(store, store.repo, now, limit=limit)
    if (push := push_settings()).enabled:
        remaining = request.state.deadline - asyncio.get_running_loop().time()
        try:
            async with asyncio.timeout(max(0, remaining / 2)):
                await dispatch_push(store.repo, push)
        except (RuntimeFailure, TimeoutError):
            pass  # Push is best effort. In-app reminders have already committed.
    try:
        async with asyncio.timeout_at(request.state.deadline):
            await collect_artifacts(store, svc.objects, now, limit=limit)
    except (RuntimeFailure, TimeoutError):
        # Outstanding stages remain due for the next scheduler invocation.
        pass
    return ok(
        request,
        JobResult(
            reminders=counts,
            monitored_users=reconciled.count(True),
            monitoring_failed=reconciled.count(False),
        ),
    )
