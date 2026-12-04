"""Shared canonical test principals, synthetic model, and in-process app wiring."""

import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import partial

import pytest
from fastapi import HTTPException, Request
from fastapi.testclient import TestClient

from evaluations.fakes import FakeLLM
from haqmera.config import Settings
from haqmera.core.interfaces import Principal, Repository
from haqmera.schemas.common import Intent, Language, Script
from haqmera.schemas.domain import WorkerProfile
from haqmera.schemas.envelope import IntentCandidate, RoutingDecision


@pytest.fixture
def principals() -> tuple[Principal, Principal]:
    return Principal("test-worker-a", "dev"), Principal("test-worker-b", "dev")


@pytest.fixture
def fake_llm() -> FakeLLM:
    return FakeLLM(
        RoutingDecision(
            primary=IntentCandidate(
                intent=Intent.DAILY_WAGE_RECORD, confidence=0.99, extracted={"amount": "850", "date": "today"}
            ),
            detected_language=Language.URDU,
            detected_script=Script.ROMAN,
            routed_by="model",
        )
    )


@dataclass(frozen=True, slots=True)
class AppClient:
    http: TestClient
    repository: Repository
    principals: tuple[Principal, Principal]

    def headers(self, worker: int = 0) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.principals[worker].user_id}"}


@pytest.fixture
def app_client_factory(
    principals: tuple[Principal, Principal], monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[[FakeLLM], AppClient]]:
    from contextlib import ExitStack

    main = pytest.importorskip("haqmera.main", reason="Agent B FastAPI app has not been integrated")
    core = pytest.importorskip("haqmera.core.orchestrator", reason="Agent A orchestrator has not been integrated")
    storage = pytest.importorskip("haqmera.storage.factory", reason="Agent B local repository has not been integrated")
    changes = pytest.importorskip(
        "haqmera.runtime.state_changes", reason="Agent B state-change applier has not been integrated"
    )
    auth = pytest.importorskip("haqmera.security.auth", reason="Agent B auth dependency has not been integrated")

    # Application logging is process-global. Preserve pytest and other app fixtures' handlers.
    logger = logging.getLogger("haqmera")
    monkeypatch.setattr(logger, "handlers", logger.handlers.copy())
    monkeypatch.setattr(logger, "level", logger.level)
    monkeypatch.setattr(logger, "propagate", logger.propagate)
    with ExitStack() as stack:

        def create(llm: FakeLLM) -> AppClient:
            settings = Settings(
                _env_file=None,
                environment="test",
                ai_provider="disabled",
                storage_backend="local-dev",
                auth_mode="dev",
                rate_limit_per_minute=1000,
                otel_exporter="none",
                enable_dev_endpoints=True,
                history_max_messages=0,
            )
            repo = storage.build_repository(settings)
            orchestrator = core.build_core(settings, repo, llm, changes.DefaultStateChangeApplier(repo))
            app = main.create_app(settings=settings, orchestrator=orchestrator, repo=repo)

            async def authenticate(request: Request) -> Principal:
                token = request.headers.get("Authorization")
                for principal in principals:
                    if token == f"Bearer {principal.user_id}":
                        return principal
                raise HTTPException(status_code=401)

            app.dependency_overrides[auth.get_principal] = authenticate
            client = stack.enter_context(TestClient(app))
            assert client.portal is not None
            for principal in principals:
                profile = WorkerProfile(
                    user_id=principal.user_id,
                    consents={
                        "store_wage_records": True,
                        "store_profile_details": True,
                        "store_employment_details": True,
                    },
                )
                client.portal.call(partial(repo.upsert_profile, profile, expected_version=None))
            return AppClient(client, repo, principals)

        yield create


@pytest.fixture
def app_client(app_client_factory: Callable[[FakeLLM], AppClient], fake_llm: FakeLLM) -> AppClient:
    return app_client_factory(fake_llm)
