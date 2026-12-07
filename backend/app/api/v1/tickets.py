from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Header, Query, Request, Response, status

from app.api.deps import AppSettings, DbSession, ExpectedVersion, etag, wake_worker
from app.core.security import Operator, Viewer
from app.domain.enums import TicketCategory, TicketPriority, TicketStatus
from app.schemas.api import (
    AssignmentIn,
    EventOut,
    HandoffOut,
    RunOut,
    TicketCreate,
    TicketOut,
    TicketPage,
    TicketUpdate,
)
from app.services import handoffs, runs, tickets
from app.services.tickets import TicketFilters, to_out

router = APIRouter(prefix="/tickets", tags=["tickets"])


@router.get("", response_model=TicketPage)
def list_tickets(
    db: DbSession,
    _: Viewer,
    status_: Annotated[list[TicketStatus] | None, Query(alias="status")] = None,
    priority: Annotated[list[TicketPriority] | None, Query()] = None,
    category: Annotated[list[TicketCategory] | None, Query()] = None,
    assignee: str | None = None,
    q: Annotated[str | None, Query(max_length=100, description="Subject search")] = None,
    sla_breached: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: str | None = None,
) -> TicketPage:
    filters = TicketFilters(
        status=status_ or (),
        priority=priority or (),
        category=category or (),
        assignee=assignee,
        search=q,
        sla_breached=sla_breached,
    )
    items, next_cursor = tickets.list_tickets(db, filters, limit=limit, cursor=cursor)
    return TicketPage(items=[to_out(t) for t in items], next_cursor=next_cursor)


@router.post("", response_model=TicketOut, status_code=status.HTTP_201_CREATED)
def create_ticket(
    body: TicketCreate, db: DbSession, principal: Operator, response: Response
) -> TicketOut:
    ticket = tickets.create_ticket(db, body, principal.name)
    response.headers["Location"] = f"/api/v1/tickets/{ticket.id}"
    response.headers["ETag"] = etag(ticket.version)
    return to_out(ticket)


@router.get("/{ticket_id}", response_model=TicketOut)
def get_ticket(ticket_id: int, db: DbSession, _: Viewer, response: Response) -> TicketOut:
    ticket = tickets.get_ticket(db, ticket_id)
    response.headers["ETag"] = etag(ticket.version)
    return to_out(ticket)


@router.patch(
    "/{ticket_id}",
    response_model=TicketOut,
    responses={
        409: {"description": "Illegal status transition or concurrent edit"},
        412: {"description": "If-Match version is stale"},
    },
)
def update_ticket(
    ticket_id: int,
    body: TicketUpdate,
    db: DbSession,
    principal: Operator,
    version: ExpectedVersion,
    response: Response,
) -> TicketOut:
    ticket = tickets.update_ticket(db, ticket_id, body, principal.name, version)
    response.headers["ETag"] = etag(ticket.version)
    return to_out(ticket)


@router.put("/{ticket_id}/assignment", response_model=TicketOut)
def assign_ticket(
    ticket_id: int,
    body: AssignmentIn,
    db: DbSession,
    principal: Operator,
    version: ExpectedVersion,
    response: Response,
) -> TicketOut:
    ticket = tickets.assign_ticket(db, ticket_id, body, principal.name, version)
    response.headers["ETag"] = etag(ticket.version)
    return to_out(ticket)


@router.get("/{ticket_id}/events", response_model=list[EventOut])
def list_events(ticket_id: int, db: DbSession, _: Viewer) -> list[EventOut]:
    return [EventOut.model_validate(e) for e in tickets.list_events(db, ticket_id)]


@router.get("/{ticket_id}/handoffs", response_model=list[HandoffOut])
def list_handoffs(ticket_id: int, db: DbSession, _: Viewer) -> list[HandoffOut]:
    return [HandoffOut.model_validate(h) for h in handoffs.list_for_ticket(db, ticket_id)]


@router.get("/{ticket_id}/runs", response_model=list[RunOut])
def list_runs(ticket_id: int, db: DbSession, _: Viewer) -> list[RunOut]:
    return [RunOut.model_validate(r) for r in runs.list_runs(db, ticket_id)]


@router.post(
    "/{ticket_id}/runs",
    response_model=RunOut,
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        200: {"description": "Idempotent replay: the run created by an earlier request"},
        409: {"description": "Ticket not workable, or a run is already in flight"},
    },
)
def request_run(
    ticket_id: int,
    request: Request,
    db: DbSession,
    principal: Operator,
    settings: AppSettings,
    response: Response,
    idempotency_key: Annotated[str | None, Header(min_length=1, max_length=100)] = None,
) -> RunOut:
    """Queue an agent run. Processing is asynchronous: poll the returned run."""
    run, created = runs.request_run(db, ticket_id, principal.name, idempotency_key, settings)
    response.headers["Location"] = f"/api/v1/runs/{run.id}"
    if created:
        wake_worker(request)
    else:
        response.status_code = status.HTTP_200_OK
    return RunOut.model_validate(run)
