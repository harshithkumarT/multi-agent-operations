"""Test configuration.

Runs against in-memory SQLite by default (fast, no services needed). CI sets
TEST_DATABASE_URL to a real Postgres so `SKIP LOCKED`, partial indexes, JSONB
and timezone handling are exercised on the production engine too.
"""

from __future__ import annotations

import os

os.environ.update(
    {
        "ENVIRONMENT": "test",
        "DATABASE_URL": os.environ.get("TEST_DATABASE_URL", "sqlite://"),
        "AUTH_ENABLED": "true",
        "API_KEYS": "op-key:olivia:operator,sup-key:sam:supervisor,view-key:vic:viewer",
        "LLM_PROVIDER": "fake",
        "LOG_JSON": "false",
        "LOG_LEVEL": "WARNING",
        "RATE_LIMIT_PER_MINUTE": "6000",
        "RATE_LIMIT_BURST": "1000",
        "RUN_RETRY_BASE_SECONDS": "0",
        "WORKER_EMBEDDED": "false",
    }
)

from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

import app.models
from app.agents.factory import build_pipeline
from app.agents.llm import FakeLLM
from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import get_engine, get_sessionmaker
from app.main import app
from app.worker import Worker

OPERATOR = {"X-API-Key": "op-key"}
SUPERVISOR = {"X-API-Key": "sup-key"}
VIEWER = {"X-API-Key": "view-key"}


@pytest.fixture(autouse=True)
def _database() -> Iterator[None]:
    engine = get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    # Disposing first releases any connection a failed test left mid-transaction,
    # so one failure cannot cascade into "table is locked" errors everywhere.
    engine.dispose()
    Base.metadata.drop_all(engine)


@pytest.fixture(autouse=True)
def _reset_rate_limiter() -> None:
    app.state.rate_limiter.reset()


@pytest.fixture
def settings() -> Settings:
    return get_settings()


@pytest.fixture
def db() -> Iterator[Session]:
    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app, headers=OPERATOR) as test_client:
        yield test_client


@pytest.fixture
def make_worker(settings: Settings) -> Callable[..., Worker]:
    def _make(llm: FakeLLM | None = None) -> Worker:
        return Worker(settings, pipeline=build_pipeline(settings, llm or FakeLLM()))

    return _make


@pytest.fixture
def create_ticket(client: TestClient) -> Callable[..., dict]:
    def _create(**overrides: object) -> dict:
        body = {
            "subject": "How do I change my delivery address?",
            "message": "How do I change my delivery address in the app before the order ships?",
            "category": "order",
            "priority": "medium",
        } | overrides
        response = client.post("/api/v1/tickets", json=body)
        assert response.status_code == 201, response.text
        return response.json()

    return _create
