"""Build the HTTP application's dependencies lazily and keep test injection explicit."""

from asyncio import Lock
from functools import cached_property
from importlib.util import find_spec
from typing import Any
from weakref import WeakValueDictionary

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.trace import Tracer

from haqmera.api.settings import RuntimeSettings
from haqmera.config import Environment, Settings
from haqmera.core.interfaces import LLMClient, Orchestrator, Repository
from haqmera.observability.executions import Observatory
from haqmera.observability.pricing import pricing_for
from haqmera.observability.tracing import make_tracing
from haqmera.runtime.errors import NotImplementedFeature
from haqmera.runtime.idempotency import ReplayStore
from haqmera.runtime.rate_limit import DailyQuota, FirestoreWindowLimiter, TokenBucketLimiter
from haqmera.runtime.state_changes import DefaultStateChangeApplier
from haqmera.security.auth import FirebaseVerifier
from haqmera.storage.factory import build_repository
from haqmera.storage.local import LocalDevRepository
from haqmera.storage.objects import GCSObjectStore, LocalObjectStore, build_object_store


class Services:
    def __init__(self, settings: Settings | None, orchestrator: Orchestrator | None, repo: Repository | None) -> None:
        self._settings = settings
        self._orchestrator = orchestrator
        self._repo = repo
        self.observatory = Observatory()
        self.llm: LLMClient | None = None
        self._object_locks: WeakValueDictionary[str, Lock] = WeakValueDictionary()

    @cached_property
    def settings(self) -> Settings:
        return self._settings if self._settings is not None else RuntimeSettings()

    @cached_property
    def repo(self) -> Repository:
        if self._repo is None:
            return build_repository(self.settings)
        if self.settings.environment == Environment.PRODUCTION and self._repo.backend_name == "local-dev":
            raise ValueError("Production requires Firestore.")
        return self._repo

    @cached_property
    def replay(self) -> ReplayStore:
        repo = self.repo
        if isinstance(repo, LocalDevRepository):
            return repo
        from haqmera.storage.firestore import FirestoreRepository

        if isinstance(repo, FirestoreRepository):
            return repo
        return LocalDevRepository()

    @cached_property
    def limiter(self) -> TokenBucketLimiter:
        return TokenBucketLimiter(self.settings.rate_limit_per_minute)

    @cached_property
    def shared_limiter(self) -> FirestoreWindowLimiter | None:
        """Cross-instance limit when storage is Firestore; None for local development."""
        from haqmera.storage.firestore import FirestoreRepository

        repo = self.repo
        if isinstance(repo, FirestoreRepository):
            return FirestoreWindowLimiter(repo.client, self.settings.rate_limit_per_minute)
        return None

    @cached_property
    def paid_quota(self) -> DailyQuota:
        """Per-user daily cap on paid routes (shared through Firestore in production)."""
        from haqmera.storage.firestore import FirestoreRepository

        repo = self.repo
        client = repo.client if isinstance(repo, FirestoreRepository) else None
        return DailyQuota(self.settings.paid_requests_per_day, client=client, namespace="paid-day")

    @cached_property
    def firebase(self) -> FirebaseVerifier:
        return FirebaseVerifier(self.settings)

    @cached_property
    def provider(self) -> TracerProvider:
        return make_tracing(self.settings)

    @cached_property
    def tracer(self) -> Tracer:
        return self.provider.get_tracer("haqmera.api")

    @cached_property
    def objects(self) -> GCSObjectStore | LocalObjectStore:
        return build_object_store(self.settings)

    def object_lock(self, user_id: str) -> Lock:
        lock = self._object_locks.get(user_id)
        if lock is None:
            lock = Lock()
            self._object_locks[user_id] = lock
        return lock

    @cached_property
    def model_client(self) -> LLMClient | None:
        if self.llm is None:
            from haqmera.models.factory import build_llm_client

            self.llm = build_llm_client(self.settings, pricing_for(self.settings))
        return self.llm

    @cached_property
    def orchestrator(self) -> Orchestrator:
        if self._orchestrator is not None:
            return self._orchestrator
        if find_spec("haqmera.core.orchestrator") is None or find_spec("haqmera.models.factory") is None:
            raise NotImplementedFeature()
        from haqmera.core.orchestrator import build_core

        return build_core(
            self.settings, _CoreRepository(self.repo), self.model_client, DefaultStateChangeApplier(self.repo)
        )

    async def close(self) -> None:
        if "firebase" in self.__dict__:
            self.firebase.close()
        if "provider" in self.__dict__:
            self.provider.shutdown()
        close_llm = getattr(self.llm, "aclose", None)
        if close_llm is not None:
            await close_llm()


class _CoreRepository:
    """The API owns final execution telemetry, including when its delegate times out."""

    def __init__(self, repo: Repository) -> None:
        self._repo = repo

    @property
    def diary_backend(self) -> Repository:
        # Diary transactions must use the concrete repository's Firestore client or local lock.
        return self._repo

    def __getattr__(self, name: str) -> Any:
        return getattr(self._repo, name)

    async def record_execution(self, _user_id: str, _record: dict[str, Any]) -> None:
        # The API writes one canonical execution record after the delegate returns.
        pass
