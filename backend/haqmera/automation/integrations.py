"""Late-bound interfaces to the Phase 3 storage and monitoring implementations."""

from haqmera.core.interfaces import Repository
from haqmera.core.phase3 import DiaryStore


def diary_store(repo: Repository) -> DiaryStore | None:
    try:
        from haqmera.storage.diary import build_diary_store
    except ModuleNotFoundError as exc:
        if exc.name != "haqmera.storage.diary":
            raise
        return None
    return build_diary_store(repo, enforce_wage_consent=True)
