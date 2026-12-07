from __future__ import annotations

from collections.abc import Callable

from fastapi.testclient import TestClient

from tests.conftest import VIEWER


def test_create_returns_location_etag_and_sla(client: TestClient) -> None:
    response = client.post(
        "/api/v1/tickets",
        json={
            "subject": "Package missing",
            "message": "Tracking says delivered but nothing arrived.",
            "category": "order",
            "priority": "urgent",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert response.headers["location"] == f"/api/v1/tickets/{body['id']}"
    assert response.headers["etag"] == 'W/"1"'
    assert body["status"] == "open"
    assert body["sla_breached"] is False
    assert body["allowed_transitions"] == ["pending_customer", "escalated", "resolved"]


def test_validation_errors_use_problem_details(client: TestClient) -> None:
    response = client.post(
        "/api/v1/tickets",
        json={"subject": "x", "message": "", "category": "nope", "unknown": 1},
    )
    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["code"] == "validation_error"
    assert body["request_id"] == response.headers["x-request-id"]
    bad_fields = {tuple(e["loc"])[-1] for e in body["errors"]}
    assert {"subject", "message", "category", "unknown"} <= bad_fields


def test_missing_ticket_is_404_problem(client: TestClient) -> None:
    response = client.get("/api/v1/tickets/999")
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


def test_list_filters_and_keyset_pagination(
    client: TestClient, create_ticket: Callable[..., dict]
) -> None:
    ids = [
        create_ticket(subject=f"Billing question {i}", category="billing")["id"] for i in range(5)
    ]
    create_ticket(subject="Order question", category="order", priority="high")

    params = {"category": "billing", "limit": 2}
    page1 = client.get("/api/v1/tickets", params=params).json()
    page2 = client.get("/api/v1/tickets", params=params | {"cursor": page1["next_cursor"]}).json()
    page3 = client.get("/api/v1/tickets", params=params | {"cursor": page2["next_cursor"]}).json()

    seen = [t["id"] for page in (page1, page2, page3) for t in page["items"]]
    assert seen == sorted(ids, reverse=True)
    assert page3["next_cursor"] is None

    high = client.get("/api/v1/tickets", params={"priority": ["high", "urgent"]}).json()
    assert [t["subject"] for t in high["items"]] == ["Order question"]


def test_invalid_cursor_is_400(client: TestClient) -> None:
    response = client.get("/api/v1/tickets", params={"cursor": "abc"})
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_cursor"


def test_search_treats_wildcards_literally(
    client: TestClient, create_ticket: Callable[..., dict]
) -> None:
    create_ticket(subject="Discount 100% off not applied")
    create_ticket(subject="Discount not applied")
    results = client.get("/api/v1/tickets", params={"q": "100%"}).json()["items"]
    assert [t["subject"] for t in results] == ["Discount 100% off not applied"]


def test_status_change_is_audited(client: TestClient, create_ticket: Callable[..., dict]) -> None:
    ticket = create_ticket()
    response = client.patch(
        f"/api/v1/tickets/{ticket['id']}",
        json={"status": "resolved", "note": "Answered by phone"},
        headers={"If-Match": 'W/"1"'},
    )
    assert response.status_code == 200
    assert response.json()["resolved_at"] is not None
    assert response.headers["etag"] == 'W/"2"'

    events = client.get(f"/api/v1/tickets/{ticket['id']}/events").json()
    change = events[-1]
    assert change["type"] == "ticket.status_changed"
    assert change["actor"] == "olivia"
    assert change["data"] == {"from": "open", "to": "resolved"}
    assert change["note"] == "Answered by phone"


def test_illegal_transition_is_409_with_allowed_targets(
    client: TestClient, create_ticket: Callable[..., dict]
) -> None:
    ticket = create_ticket()
    response = client.patch(f"/api/v1/tickets/{ticket['id']}", json={"status": "closed"})
    assert response.status_code == 409
    assert response.json()["code"] == "invalid_transition"
    assert response.json()["allowed"] == ["escalated", "pending_customer", "resolved"]


def test_stale_if_match_is_rejected(client: TestClient, create_ticket: Callable[..., dict]) -> None:
    ticket = create_ticket()
    url = f"/api/v1/tickets/{ticket['id']}"
    assert client.patch(url, json={"priority": "high"}, headers={"If-Match": 'W/"1"'}).is_success

    lost_update = client.patch(url, json={"priority": "low"}, headers={"If-Match": 'W/"1"'})
    assert lost_update.status_code == 412
    assert lost_update.json()["current_version"] == 2


def test_reprioritising_moves_the_sla(
    client: TestClient, create_ticket: Callable[..., dict]
) -> None:
    ticket = create_ticket(priority="low")
    updated = client.patch(f"/api/v1/tickets/{ticket['id']}", json={"priority": "urgent"}).json()
    assert updated["sla_due_at"] < ticket["sla_due_at"]
    diff = client.get(f"/api/v1/tickets/{ticket['id']}/events").json()[-1]["data"]
    assert diff == {"priority": {"from": "low", "to": "urgent"}}


def test_explicit_null_for_required_field_is_rejected(
    client: TestClient, create_ticket: Callable[..., dict]
) -> None:
    ticket = create_ticket()
    response = client.patch(f"/api/v1/tickets/{ticket['id']}", json={"status": None})
    assert response.status_code == 422


def test_assignment(client: TestClient, create_ticket: Callable[..., dict]) -> None:
    ticket = create_ticket()
    response = client.put(f"/api/v1/tickets/{ticket['id']}/assignment", json={"assignee": "priya"})
    assert response.json()["assignee"] == "priya"
    mine = client.get("/api/v1/tickets", params={"assignee": "priya"}).json()["items"]
    assert [t["id"] for t in mine] == [ticket["id"]]


def test_viewer_can_read_but_not_write(
    client: TestClient, create_ticket: Callable[..., dict]
) -> None:
    ticket = create_ticket()
    assert client.get(f"/api/v1/tickets/{ticket['id']}", headers=VIEWER).status_code == 200

    response = client.patch(
        f"/api/v1/tickets/{ticket['id']}", json={"priority": "low"}, headers=VIEWER
    )
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"


def test_requests_without_valid_key_are_401(client: TestClient) -> None:
    assert client.get("/api/v1/tickets", headers={"X-API-Key": ""}).status_code == 401
    assert client.get("/api/v1/tickets", headers={"X-API-Key": "wrong"}).status_code == 401
