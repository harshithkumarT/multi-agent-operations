from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.main import app
from app.worker import Worker
from tests.conftest import SUPERVISOR

BACKEND = Path(__file__).resolve().parents[2]


@pytest.fixture
def escalated_ticket(
    client: TestClient, create_ticket: Callable[..., dict], make_worker: Callable[..., Worker]
) -> dict:
    ticket = create_ticket(subject="Chargeback", message="I will file a chargeback with my bank")
    client.post(f"/api/v1/tickets/{ticket['id']}/runs")
    make_worker().drain()
    return client.get(f"/api/v1/tickets/{ticket['id']}").json()


class TestHandoffs:
    def test_accept_assigns_ticket_to_the_human(
        self, client: TestClient, escalated_ticket: dict
    ) -> None:
        handoff = client.get("/api/v1/handoffs").json()[0]
        accepted = client.post(f"/api/v1/handoffs/{handoff['id']}/accept")
        assert accepted.status_code == 200
        assert accepted.json()["accepted_by"] == "olivia"

        ticket = client.get(f"/api/v1/tickets/{escalated_ticket['id']}").json()
        assert ticket["assignee"] == "olivia"
        assert client.get("/api/v1/handoffs").json() == []  # queue drained

    def test_accept_is_idempotent_for_same_agent(
        self, client: TestClient, escalated_ticket: dict
    ) -> None:
        handoff_id = client.get("/api/v1/handoffs").json()[0]["id"]
        assert client.post(f"/api/v1/handoffs/{handoff_id}/accept").status_code == 200
        assert client.post(f"/api/v1/handoffs/{handoff_id}/accept").status_code == 200

    def test_second_agent_cannot_steal_an_accepted_handoff(
        self, client: TestClient, escalated_ticket: dict
    ) -> None:
        handoff_id = client.get("/api/v1/handoffs").json()[0]["id"]
        client.post(f"/api/v1/handoffs/{handoff_id}/accept")
        steal = client.post(f"/api/v1/handoffs/{handoff_id}/accept", headers=SUPERVISOR)
        assert steal.status_code == 409
        assert steal.json()["accepted_by"] == "olivia"


class TestPlatform:
    def test_health_endpoints(self, client: TestClient) -> None:
        assert client.get("/health/live").json() == {"status": "ok"}
        assert client.get("/health/ready").json() == {"status": "ok", "database": "up"}

    def test_request_id_is_propagated_or_generated(self, client: TestClient) -> None:
        echoed = client.get("/health/live", headers={"X-Request-ID": "abc-123"})
        assert echoed.headers["x-request-id"] == "abc-123"
        generated = client.get("/health/live")
        assert len(generated.headers["x-request-id"]) == 32

    def test_metrics_exposes_request_and_agent_series(
        self, client: TestClient, escalated_ticket: dict
    ) -> None:
        body = client.get("/metrics").text
        assert 'http_requests_total{method="GET",route="/api/v1/tickets/{ticket_id}"' in body
        assert "agent_runs_total" in body
        assert "llm_tokens_total" in body

    def test_rate_limit_returns_429_with_retry_after(self, client: TestClient) -> None:
        limiter = app.state.rate_limiter
        original = (limiter._capacity, limiter._refill_per_second)
        limiter._capacity, limiter._refill_per_second = 2.0, 1 / 60
        try:
            statuses = [client.get("/api/v1/tickets").status_code for _ in range(3)]
            throttled = client.get("/api/v1/tickets")
        finally:
            limiter._capacity, limiter._refill_per_second = original
        assert statuses == [200, 200, 429]
        assert throttled.headers["retry-after"] == "60"
        assert throttled.json()["code"] == "rate_limited"
        # Health checks are never throttled.
        assert client.get("/health/live").status_code == 200

    def test_cors_preflight_allows_configured_origin(self, client: TestClient) -> None:
        response = client.options(
            "/api/v1/tickets",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "PATCH",
                "Access-Control-Request-Headers": "if-match,x-api-key",
            },
        )
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == "http://localhost:3000"

    def test_openapi_document_is_published(self, client: TestClient) -> None:
        paths = client.get("/openapi.json").json()["paths"]
        assert "/api/v1/tickets/{ticket_id}/runs" in paths


def test_migrations_match_models(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Upgrading from empty produces exactly the ORM schema, and downgrade works."""
    from app.core.config import get_settings

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'm.db'}")
    get_settings.cache_clear()
    try:
        cfg = Config(str(BACKEND / "alembic.ini"))
        command.upgrade(cfg, "head")
        command.check(cfg)  # raises if autogenerate would emit any operation
        command.downgrade(cfg, "base")
    finally:
        get_settings.cache_clear()
