"""Ticket lifecycle.

Status changes are only legal along these edges. Both humans (PATCH) and the
agent pipeline go through `assert_transition`, so neither can, say, silently
reopen a closed ticket.

    open ──────────────┬──► pending_customer ──┐
      │                │          │            │
      ├──► escalated ◄─┴──────────┘            │
      │        │                               │
      └────────┴──────────► resolved ◄─────────┘
                               │  ▲
                               ▼  │ (reopen)
                             closed / open
"""

from __future__ import annotations

from app.core.errors import InvalidTransitionError
from app.domain.enums import AgentAction, TicketStatus

S = TicketStatus

TRANSITIONS: dict[TicketStatus, frozenset[TicketStatus]] = {
    S.OPEN: frozenset({S.PENDING_CUSTOMER, S.ESCALATED, S.RESOLVED}),
    S.PENDING_CUSTOMER: frozenset({S.OPEN, S.ESCALATED, S.RESOLVED}),
    S.ESCALATED: frozenset({S.OPEN, S.PENDING_CUSTOMER, S.RESOLVED}),
    S.RESOLVED: frozenset({S.OPEN, S.CLOSED}),
    S.CLOSED: frozenset(),
}

# Tickets the agent pipeline is allowed to work on. Escalated tickets belong to
# a human; resolved/closed tickets are done.
AGENT_WORKABLE = frozenset({S.OPEN, S.PENDING_CUSTOMER})

ACTION_TO_STATUS: dict[AgentAction, TicketStatus] = {
    AgentAction.RESOLVE: S.RESOLVED,
    AgentAction.REQUEST_INFO: S.PENDING_CUSTOMER,
    AgentAction.ESCALATE: S.ESCALATED,
}


def can_transition(current: TicketStatus, target: TicketStatus) -> bool:
    return target in TRANSITIONS[current]


def assert_transition(current: TicketStatus, target: TicketStatus) -> None:
    if current == target:
        return
    if not can_transition(current, target):
        raise InvalidTransitionError(
            f"Cannot move ticket from '{current}' to '{target}'",
            current=current.value,
            target=target.value,
            allowed=sorted(s.value for s in TRANSITIONS[current]),
        )


def allowed_next(current: TicketStatus) -> list[TicketStatus]:
    return sorted(TRANSITIONS[current], key=lambda s: list(TicketStatus).index(s))
