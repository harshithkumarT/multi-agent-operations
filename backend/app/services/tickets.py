"""Ticket use cases.

Each public function is one unit of work: it validates, mutates, appends an
audit event and commits. Concurrent edits are caught twice - by the explicit
`If-Match` version check (fast, gives the client a 412), and by SQLAlchemy's
version counter at flush time (catches the race between check and write).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.core.errors import BadRequestError, ConflictError, NotFoundError, PreconditionFailedError
from app.db.base import utcnow
from app.domain import sla
from app.domain.enums import EventType, TicketCategory, TicketPriority, TicketStatus
from app.domain.state_machine import allowed_next, assert_transition
from app.models import Ticket, TicketEvent
from app.schemas.api import AssignmentIn, TicketCreate, TicketOut, TicketUpdate


class InvalidCursorError(BadRequestError):
    code = "invalid_cursor"


def record_event(
    db: Session,
    ticket_id: int,
    type: EventType,
    actor: str,
    data: dict[str, Any] | None = None,
    note: str | None = None,
) -> None:
    db.add(TicketEvent(ticket_id=ticket_id, type=type, actor=actor, data=data or {}, note=note))


def to_out(ticket: Ticket, now: datetime | None = None) -> TicketOut:
    now = now or datetime.now(UTC)
    return TicketOut.model_validate(
        {
            **{column.key: getattr(ticket, column.key) for column in Ticket.__table__.columns},
            "sla_breached": sla.is_breached(
                ticket.status, ticket.sla_due_at, now, ticket.resolved_at
            ),
            "allowed_transitions": allowed_next(ticket.status),
        }
    )


def get_ticket(db: Session, ticket_id: int, *, for_update: bool = False) -> Ticket:
    stmt = select(Ticket).where(Ticket.id == ticket_id)
    if for_update:
        stmt = stmt.with_for_update()
    ticket = db.scalars(stmt).one_or_none()
    if ticket is None:
        raise NotFoundError(f"Ticket {ticket_id} not found")
    return ticket


def _check_version(ticket: Ticket, expected_version: int | None) -> None:
    if expected_version is not None and ticket.version != expected_version:
        raise PreconditionFailedError(
            "Ticket was modified by someone else; reload and retry",
            current_version=ticket.version,
        )


def _commit(db: Session) -> None:
    try:
        db.commit()
    except StaleDataError as exc:
        db.rollback()
        raise ConflictError("Ticket was modified concurrently; reload and retry") from exc


def create_ticket(db: Session, data: TicketCreate, actor: str) -> Ticket:
    now = utcnow()
    ticket = Ticket(
        subject=data.subject,
        message=data.message,
        category=data.category,
        priority=data.priority,
        requester_email=data.requester_email,
        status=TicketStatus.OPEN,
        sla_due_at=sla.sla_due_at(now, data.priority),
        created_at=now,
        updated_at=now,
    )
    db.add(ticket)
    db.flush()
    record_event(
        db,
        ticket.id,
        EventType.CREATED,
        actor,
        {"category": data.category.value, "priority": data.priority.value},
    )
    db.commit()
    return ticket


def apply_status(ticket: Ticket, target: TicketStatus, now: datetime) -> None:
    """Move a ticket to `target`, enforcing the lifecycle. Does not commit."""
    assert_transition(ticket.status, target)
    ticket.status = target
    if target is TicketStatus.RESOLVED:
        ticket.resolved_at = now
    elif target is TicketStatus.OPEN:
        ticket.resolved_at = None


def update_ticket(
    db: Session,
    ticket_id: int,
    data: TicketUpdate,
    actor: str,
    expected_version: int | None,
) -> Ticket:
    ticket = get_ticket(db, ticket_id)
    _check_version(ticket, expected_version)
    now = utcnow()
    changes = data.model_dump(exclude_unset=True, exclude={"note"})

    target = changes.pop("status", None)
    if target is not None and target != ticket.status:
        previous = ticket.status
        apply_status(ticket, target, now)
        record_event(
            db,
            ticket.id,
            EventType.STATUS_CHANGED,
            actor,
            {"from": previous.value, "to": ticket.status.value},
            data.note,
        )

    diff = {
        field: {"from": _jsonable(getattr(ticket, field)), "to": _jsonable(value)}
        for field, value in changes.items()
        if getattr(ticket, field) != value
    }
    for field in diff:
        setattr(ticket, field, changes[field])
    if "priority" in diff:
        # Re-prioritising moves the SLA clock, measured from creation.
        ticket.sla_due_at = sla.sla_due_at(ticket.created_at, ticket.priority)
    if diff:
        record_event(db, ticket.id, EventType.UPDATED, actor, diff, data.note)

    _commit(db)
    return ticket


def assign_ticket(
    db: Session,
    ticket_id: int,
    data: AssignmentIn,
    actor: str,
    expected_version: int | None,
) -> Ticket:
    ticket = get_ticket(db, ticket_id)
    _check_version(ticket, expected_version)
    if ticket.status is TicketStatus.CLOSED:
        raise ConflictError("Closed tickets cannot be reassigned")
    if ticket.assignee != data.assignee:
        record_event(
            db,
            ticket.id,
            EventType.ASSIGNED,
            actor,
            {"from": ticket.assignee, "to": data.assignee},
        )
        ticket.assignee = data.assignee
        _commit(db)
    return ticket


@dataclass(frozen=True, slots=True)
class TicketFilters:
    status: Sequence[TicketStatus] = ()
    priority: Sequence[TicketPriority] = ()
    category: Sequence[TicketCategory] = ()
    assignee: str | None = None
    search: str | None = None
    sla_breached: bool | None = None


def _apply_filters(stmt: Select[tuple[Ticket]], f: TicketFilters) -> Select[tuple[Ticket]]:
    if f.status:
        stmt = stmt.where(Ticket.status.in_(f.status))
    if f.priority:
        stmt = stmt.where(Ticket.priority.in_(f.priority))
    if f.category:
        stmt = stmt.where(Ticket.category.in_(f.category))
    if f.assignee:
        stmt = stmt.where(Ticket.assignee == f.assignee)
    if f.search:
        # Escape LIKE wildcards so user input is matched literally.
        term = f.search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(Ticket.subject.ilike(f"%{term}%", escape="\\"))
    if f.sla_breached is not None:
        active = Ticket.status.notin_([TicketStatus.RESOLVED, TicketStatus.CLOSED])
        breached = active & (Ticket.sla_due_at < utcnow())
        stmt = stmt.where(breached if f.sla_breached else ~breached)
    return stmt


def list_tickets(
    db: Session,
    filters: TicketFilters,
    *,
    limit: int,
    cursor: str | None,
) -> tuple[list[Ticket], str | None]:
    """Keyset pagination, newest first. Stable under concurrent inserts,
    unlike OFFSET, and O(limit) regardless of page depth."""
    stmt = _apply_filters(select(Ticket), filters).order_by(Ticket.id.desc()).limit(limit + 1)
    if cursor:
        try:
            stmt = stmt.where(Ticket.id < int(cursor))
        except ValueError as exc:
            raise InvalidCursorError("Invalid cursor") from exc
    rows = list(db.scalars(stmt))
    next_cursor = str(rows[limit - 1].id) if len(rows) > limit else None
    return rows[:limit], next_cursor


def list_events(db: Session, ticket_id: int) -> list[TicketEvent]:
    get_ticket(db, ticket_id)
    stmt = select(TicketEvent).where(TicketEvent.ticket_id == ticket_id).order_by(TicketEvent.id)
    return list(db.scalars(stmt))


def _jsonable(value: Any) -> Any:
    return value.value if hasattr(value, "value") else value
