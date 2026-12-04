"""Phase 2 HTTP fixtures using the normal auth and FastAPI lifespan."""

import logging

import pytest

from evaluations.phase2.fakes import ExtractionFake
from evaluations.phase2.http import make_client, settings_for, worker_for


@pytest.fixture
def app_client(monkeypatch):
    logger = logging.getLogger("haqmera")
    monkeypatch.setattr(logger, "handlers", logger.handlers.copy())
    monkeypatch.setattr(logger, "level", logger.level)
    monkeypatch.setattr(logger, "propagate", logger.propagate)
    settings = settings_for("mock")
    client, repo = make_client(settings)
    with client:
        yield client, repo, settings


@pytest.fixture
def workers(app_client):
    client, _, settings = app_client
    return worker_for(client, "phase2-worker-a", settings), worker_for(client, "phase2-worker-b", settings)


@pytest.fixture
def worker(workers):
    return workers[0]


@pytest.fixture
def fake_llm(monkeypatch):
    model = ExtractionFake()
    monkeypatch.setattr("haqmera.api.assistant._llm", lambda _: model)
    return model
