"""Resolution SLA targets per priority."""

from __future__ import annotations

from datetime import datetime, timedelta

from app.domain.enums import TicketPriority, TicketStatus

RESOLUTION_TARGET: dict[TicketPriority, timedelta] = {
    TicketPriority.URGENT: timedelta(hours=1),
    TicketPriority.HIGH: timedelta(hours=4),
    TicketPriority.MEDIUM: timedelta(hours=24),
    TicketPriority.LOW: timedelta(hours=72),
}

_TERMINAL = frozenset({TicketStatus.RESOLVED, TicketStatus.CLOSED})


def sla_due_at(created_at: datetime, priority: TicketPriority) -> datetime:
    return created_at + RESOLUTION_TARGET[priority]


def is_breached(
    status: TicketStatus,
    due_at: datetime,
    now: datetime,
    resolved_at: datetime | None = None,
) -> bool:
    if status in _TERMINAL:
        return resolved_at is not None and resolved_at > due_at
    return now > due_at
