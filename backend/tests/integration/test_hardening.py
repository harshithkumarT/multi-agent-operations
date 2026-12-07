"""Regression tests for defects found in the independent review of v2."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import update

from app.core.config import Environment, LLMProvider, Settings
from app.db.base import utcnow
from app.db.session import session_scope
from app.domain.enums import RunStatus
from app.main import app
from app.models import AgentRun
from app.services import runs
from app.worker import Worker


def _queue(client: TestClient, ticket_id: int) -> str:
    return client.post(f"/api/v1/tickets/{ticket_id}/runs").json()["id"]


def test_run_that_keeps_crashing_its_worker_is_failed_not_reclaimed_forever(
    client: TestClient, create_ticket: Callable[..., dict], settings: Settings
) -> None:
    ticket = create_ticket()
    run_id = _queue(client, ticket["id"])
    # Final attempt claimed, then the worker died: lease expired, still RUNNING.
    with session_scope() as db:
        db.execute(
            update(AgentRun).values(
                status=RunStatus.RUNNING,
                attempts=settings.run_max_attempts,
                worker_id="dead-worker",
                lease_expires_at=utcnow() - timedelta(seconds=1),
            )
        )

    with session_scope() as db:
        assert runs.claim_next(db, "live-worker", settings) is None

    run = client.get(f"/api/v1/runs/{run_id}").json()
    assert run["status"] == "failed"
    assert "Lease expired" in run["error"]
    assert client.get(f"/api/v1/tickets/{ticket['id']}").json()["status"] == "escalated"


def test_crash_while_persisting_result_still_ends_in_terminal_state(
    client: TestClient,
    create_ticket: Callable[..., dict],
    make_worker: Callable[..., Worker],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken_finalise(*args: object, **kwargs: object) -> None:
        raise RuntimeError("database rejected the write")

    monkeypatch.setattr(runs, "_finalise", broken_finalise)
    ticket = create_ticket()
    run_id = _queue(client, ticket["id"])
    make_worker().drain()

    run = client.get(f"/api/v1/runs/{run_id}").json()
    assert run["status"] == "failed"
    assert "database rejected the write" in run["error"]
    assert client.get(f"/api/v1/tickets/{ticket['id']}").json()["status"] == "escalated"


def test_empty_idempotency_key_is_rejected(
    client: TestClient, create_ticket: Callable[..., dict]
) -> None:
    ticket = create_ticket()
    response = client.post(f"/api/v1/tickets/{ticket['id']}/runs", headers={"Idempotency-Key": ""})
    assert response.status_code == 422


def test_spraying_random_api_keys_does_not_bypass_rate_limit(client: TestClient) -> None:
    limiter = app.state.rate_limiter
    original = (limiter._capacity, limiter._refill_per_second)
    limiter._capacity, limiter._refill_per_second = 3.0, 1 / 60
    try:
        statuses = [
            client.get("/api/v1/tickets", headers={"X-API-Key": f"guess-{i}"}).status_code
            for i in range(5)
        ]
    finally:
        limiter._capacity, limiter._refill_per_second = original
    assert statuses == [401, 401, 401, 429, 429]


def test_unhandled_error_is_problem_json_with_cors_and_request_id(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import stats

    def explode(db: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(stats, "compute", explode)
    response = client.get(
        "/api/v1/stats", headers={"Origin": "http://localhost:3000", "X-Request-ID": "req-42"}
    )
    assert response.status_code == 500
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert response.headers["x-request-id"] == "req-42"
    body = response.json()
    assert body["request_id"] == "req-42"
    assert body["code"] == "internal_error"
    assert "boom" not in response.text  # no internals leaked


@pytest.mark.parametrize("header", ["3", '"3', "W/3", "garbage"])
def test_malformed_if_match_is_400(
    client: TestClient, create_ticket: Callable[..., dict], header: str
) -> None:
    ticket = create_ticket()
    response = client.patch(
        f"/api/v1/tickets/{ticket['id']}", json={"priority": "low"}, headers={"If-Match": header}
    )
    assert response.status_code == 400


def test_nul_bytes_are_rejected_at_the_edge(client: TestClient) -> None:
    response = client.post(
        "/api/v1/tickets",
        json={"subject": "Hello", "message": "bad" + chr(0) + "byte", "category": "support"},
    )
    assert response.status_code == 422


def test_handoff_on_closed_ticket_cannot_be_accepted(
    client: TestClient, create_ticket: Callable[..., dict], make_worker: Callable[..., Worker]
) -> None:
    ticket = create_ticket(subject="Chargeback", message="I will file a chargeback")
    _queue(client, ticket["id"])
    make_worker().drain()
    url = f"/api/v1/tickets/{ticket['id']}"
    client.patch(url, json={"status": "resolved"})
    client.patch(url, json={"status": "closed"})

    handoff_id = client.get(f"{url}/handoffs").json()[0]["id"]
    response = client.post(f"/api/v1/handoffs/{handoff_id}/accept")
    assert response.status_code == 409
    assert client.get(url).json()["assignee"] is None


class TestStartupValidation:
    production = {
        "environment": Environment.PRODUCTION,
        "database_url": "postgresql://u:p@h/db",
        "api_keys": SecretStr("k:svc:operator"),
        "llm_provider": LLMProvider.OPENAI,
        "openai_api_key": SecretStr("sk-test"),
    }

    def test_auth_cannot_be_disabled_in_production(self) -> None:
        with pytest.raises(ValueError, match="AUTH_ENABLED"):
            Settings(**self.production, auth_enabled=False).validate_for_runtime()

    @pytest.mark.parametrize("raw", ["just-a-key", "k:name", "k:name:admin", "k::operator"])
    def test_malformed_api_keys_fail_at_startup(self, raw: str) -> None:
        with pytest.raises(ValidationError):
            Settings(api_keys=SecretStr(raw))

    def test_lease_must_outlast_worst_case_pipeline(self) -> None:
        settings = Settings(llm_timeout_seconds=60, llm_max_retries=2, run_lease_seconds=300)
        with pytest.raises(ValueError, match="RUN_LEASE_SECONDS"):
            settings.validate_for_runtime()
