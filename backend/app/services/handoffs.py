from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.db.base import utcnow
from app.domain.enums import EventType, HandoffStatus, TicketStatus
from app.models import Handoff
from app.services.tickets import get_ticket, record_event


def list_for_ticket(db: Session, ticket_id: int) -> list[Handoff]:
    get_ticket(db, ticket_id)
    stmt = select(Handoff).where(Handoff.ticket_id == ticket_id).order_by(Handoff.id)
    return list(db.scalars(stmt))


def list_queue(db: Session, status: HandoffStatus | None, limit: int) -> list[Handoff]:
    stmt = select(Handoff).order_by(Handoff.created_at).limit(limit)
    if status is not None:
        stmt = stmt.where(Handoff.status == status)
    return list(db.scalars(stmt))


def accept(db: Session, handoff_id: int, actor: str) -> Handoff:
    """A human takes ownership of an escalated ticket.

    The handoff row is locked so two agents clicking "accept" at the same time
    cannot both win.
    """
    handoff = db.scalars(
        select(Handoff).where(Handoff.id == handoff_id).with_for_update()
    ).one_or_none()
    if handoff is None:
        raise NotFoundError(f"Handoff {handoff_id} not found")
    if handoff.status is HandoffStatus.ACCEPTED:
        if handoff.accepted_by == actor:
            return handoff  # idempotent retry
        raise ConflictError(
            f"Handoff already accepted by {handoff.accepted_by}",
            accepted_by=handoff.accepted_by,
        )

    ticket = get_ticket(db, handoff.ticket_id, for_update=True)
    if ticket.status is TicketStatus.CLOSED:
        raise ConflictError("Ticket is closed; nothing to take over")

    now = utcnow()
    handoff.status = HandoffStatus.ACCEPTED
    handoff.accepted_by = actor
    handoff.accepted_at = now

    previous_assignee = ticket.assignee
    ticket.assignee = actor
    record_event(db, ticket.id, EventType.HANDOFF_ACCEPTED, actor, {"handoff_id": handoff.id})
    if previous_assignee != actor:
        record_event(
            db, ticket.id, EventType.ASSIGNED, actor, {"from": previous_assignee, "to": actor}
        )
    db.commit()
    return handoff
