"""Run lifecycle: queueing, idempotency, execution, retries, fencing, fail-safe."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.agents.contracts import RoutingDecision, SpecialistDecision
from app.agents.llm import FakeLLM, LLMError
from app.core.config import Settings
from app.db.base import utcnow
from app.db.session import session_scope
from app.domain.enums import AgentAction, RunStatus, Specialist
from app.models import AgentRun
from app.services import runs
from app.worker import Worker


def _queue(client: TestClient, ticket_id: int, key: str | None = None):  # type: ignore[no-untyped-def]
    headers = {"Idempotency-Key": key} if key else {}
    return client.post(f"/api/v1/tickets/{ticket_id}/runs", headers=headers)


def test_self_serve_question_is_resolved_automatically(
    client: TestClient, create_ticket: Callable[..., dict], make_worker: Callable[..., Worker]
) -> None:
    ticket = create_ticket()
    queued = _queue(client, ticket["id"])
    assert queued.status_code == 202
    assert queued.json()["status"] == "queued"
    assert queued.headers["location"] == f"/api/v1/runs/{queued.json()['id']}"

    assert make_worker().drain() == 1

    run = client.get(f"/api/v1/runs/{queued.json()['id']}").json()
    assert run["status"] == "succeeded"
    assert run["route"] == "order"
    assert run["final_action"] == "resolve"
    assert run["customer_reply"]
    assert run["attempts"] == 1
    assert float(run["cost_usd"]) > 0
    assert [s["name"] for s in run["steps"]] == [
        "redact",
        "screen",
        "route",
        "specialist.order",
        "guardrails",
    ]

    after = client.get(f"/api/v1/tickets/{ticket['id']}").json()
    assert after["status"] == "resolved"
    assert after["routed_to"] == "order"
    events = [e["type"] for e in client.get(f"/api/v1/tickets/{ticket['id']}/events").json()]
    assert events == ["ticket.created", "run.requested", "ticket.status_changed", "run.completed"]


def test_guardrail_escalation_opens_a_handoff(
    client: TestClient, create_ticket: Callable[..., dict], make_worker: Callable[..., Worker]
) -> None:
    ticket = create_ticket(
        subject="How do I update my card?", message="How do I update my card?", priority="urgent"
    )
    run_id = _queue(client, ticket["id"]).json()["id"]
    make_worker().drain()

    run = client.get(f"/api/v1/runs/{run_id}").json()
    assert run["proposed_action"] == "resolve"
    assert run["final_action"] == "escalate"
    assert run["guardrails_triggered"] == ["urgent_requires_human"]
    assert run["customer_reply"] is None  # never send a reply we overrode

    assert client.get(f"/api/v1/tickets/{ticket['id']}").json()["status"] == "escalated"
    handoffs = client.get(f"/api/v1/tickets/{ticket['id']}/handoffs").json()
    assert len(handoffs) == 1
    assert "Urgent tickets" in handoffs[0]["reason"]
    assert client.get("/api/v1/handoffs").json()[0]["id"] == handoffs[0]["id"]


def test_idempotency_key_replays_the_original_run(
    client: TestClient, create_ticket: Callable[..., dict]
) -> None:
    ticket = create_ticket()
    first = _queue(client, ticket["id"], key="retry-me")
    second = _queue(client, ticket["id"], key="retry-me")
    assert (first.status_code, second.status_code) == (202, 200)
    assert first.json()["id"] == second.json()["id"]


def test_only_one_run_in_flight_per_ticket(
    client: TestClient, create_ticket: Callable[..., dict]
) -> None:
    ticket = create_ticket()
    first = _queue(client, ticket["id"])
    second = _queue(client, ticket["id"])
    assert second.status_code == 409
    assert second.json()["active_run_id"] == first.json()["id"]


def test_agent_refuses_tickets_owned_by_a_human(
    client: TestClient, create_ticket: Callable[..., dict]
) -> None:
    ticket = create_ticket()
    client.patch(f"/api/v1/tickets/{ticket['id']}", json={"status": "escalated"})
    response = _queue(client, ticket["id"])
    assert response.status_code == 409
    assert response.json()["ticket_status"] == "escalated"


def test_transient_failure_is_retried_then_succeeds(
    client: TestClient, create_ticket: Callable[..., dict], make_worker: Callable[..., Worker]
) -> None:
    calls = {"n": 0}

    def flaky(system: str, user: str) -> RoutingDecision:
        calls["n"] += 1
        if calls["n"] == 1:
            raise LLMError("upstream timeout", transient=True)
        return RoutingDecision(route=Specialist.ORDER, confidence=0.9, rationale="r")

    ticket = create_ticket()
    run_id = _queue(client, ticket["id"]).json()["id"]
    make_worker(FakeLLM(overrides={RoutingDecision: flaky})).drain()

    run = client.get(f"/api/v1/runs/{run_id}").json()
    assert run["status"] == "succeeded"
    assert run["attempts"] == 2


def test_permanent_failure_escalates_instead_of_leaving_ticket_stuck(
    client: TestClient, create_ticket: Callable[..., dict], make_worker: Callable[..., Worker]
) -> None:
    ticket = create_ticket()
    run_id = _queue(client, ticket["id"]).json()["id"]
    llm = FakeLLM(overrides={SpecialistDecision: LLMError("schema violation", transient=False)})
    make_worker(llm).drain()

    run = client.get(f"/api/v1/runs/{run_id}").json()
    assert run["status"] == "failed"
    assert run["attempts"] == 1
    assert "schema violation" in run["error"]
    assert run["steps"][-1]["status"] == "error"

    assert client.get(f"/api/v1/tickets/{ticket['id']}").json()["status"] == "escalated"
    handoff = client.get(f"/api/v1/tickets/{ticket['id']}/handoffs").json()[0]
    assert handoff["reason"].startswith("Automation failed")


def test_retries_are_bounded(
    client: TestClient,
    create_ticket: Callable[..., dict],
    make_worker: Callable[..., Worker],
    settings: Settings,
) -> None:
    ticket = create_ticket()
    run_id = _queue(client, ticket["id"]).json()["id"]
    llm = FakeLLM(overrides={RoutingDecision: LLMError("rate limited", transient=True)})
    make_worker(llm).drain()

    run = client.get(f"/api/v1/runs/{run_id}").json()
    assert run["status"] == "failed"
    assert run["attempts"] == settings.run_max_attempts


def test_human_decision_made_during_a_run_is_not_overwritten(
    client: TestClient, create_ticket: Callable[..., dict], make_worker: Callable[..., Worker]
) -> None:
    ticket = create_ticket()

    def human_intervenes(system: str, user: str) -> SpecialistDecision:
        # Simulates an operator resolving the ticket while the model is working.
        client.patch(f"/api/v1/tickets/{ticket['id']}", json={"status": "escalated"})
        return SpecialistDecision(
            action=AgentAction.RESOLVE, confidence=0.95, customer_reply="Done", internal_note=""
        )

    run_id = _queue(client, ticket["id"]).json()["id"]
    make_worker(FakeLLM(overrides={SpecialistDecision: human_intervenes})).drain()

    assert client.get(f"/api/v1/runs/{run_id}").json()["status"] == "succeeded"
    assert client.get(f"/api/v1/tickets/{ticket['id']}").json()["status"] == "escalated"
    completed = client.get(f"/api/v1/tickets/{ticket['id']}/events").json()[-1]
    assert completed["type"] == "run.completed"
    assert completed["data"]["applied"] is False


def test_worker_that_lost_its_lease_cannot_write_results(
    client: TestClient,
    create_ticket: Callable[..., dict],
    make_worker: Callable[..., Worker],
    settings: Settings,
) -> None:
    ticket = create_ticket()
    run_id = _queue(client, ticket["id"]).json()["id"]
    slow, fast = make_worker(), make_worker()

    with session_scope() as db:
        claimed = runs.claim_next(db, slow.worker_id, settings)
        assert str(claimed) == run_id
        # Simulate the slow worker stalling past its lease.
        db.execute(update(AgentRun).values(lease_expires_at=utcnow() - timedelta(seconds=1)))

    assert fast.process_one()  # reclaims the expired lease and finishes the run
    runs.execute(claimed, slow.worker_id, slow.pipeline, settings)  # stale worker wakes up

    run = client.get(f"/api/v1/runs/{run_id}").json()
    assert run["status"] == "succeeded"
    assert run["attempts"] == 2
    completed = [
        e
        for e in client.get(f"/api/v1/tickets/{ticket['id']}/events").json()
        if e["type"] == "run.completed"
    ]
    assert len(completed) == 1


def test_claim_skips_runs_not_yet_due(
    client: TestClient, create_ticket: Callable[..., dict], settings: Settings, db: Session
) -> None:
    ticket = create_ticket()
    _queue(client, ticket["id"])
    db.execute(update(AgentRun).values(available_at=utcnow() + timedelta(minutes=5)))
    db.commit()
    with session_scope() as session:
        assert runs.claim_next(session, "w", settings) is None
    assert db.scalars(select(AgentRun.status)).one() is RunStatus.QUEUED


def test_stats_reflect_outcomes(
    client: TestClient, create_ticket: Callable[..., dict], make_worker: Callable[..., Worker]
) -> None:
    resolved = create_ticket()
    escalated = create_ticket(subject="Fraud on my account", message="Unauthorized charge, fraud")
    for t in (resolved, escalated):
        _queue(client, t["id"])
    make_worker().drain()

    stats = client.get("/api/v1/stats").json()
    assert stats["runs"]["succeeded"] == 2
    assert stats["runs"]["automation_rate"] == 0.5
    assert stats["runs"]["escalation_rate"] == 0.5
    assert stats["pending_handoffs"] == 1
    assert stats["tickets_by_status"]["resolved"] == 1
