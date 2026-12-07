from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.core.errors import InvalidTransitionError
from app.domain import sla
from app.domain.enums import TicketPriority, TicketStatus
from app.domain.state_machine import TRANSITIONS, allowed_next, assert_transition, can_transition

S = TicketStatus


class TestStateMachine:
    def test_every_status_has_an_entry(self) -> None:
        assert set(TRANSITIONS) == set(TicketStatus)

    @pytest.mark.parametrize(
        ("current", "target"),
        [
            (S.OPEN, S.RESOLVED),
            (S.OPEN, S.ESCALATED),
            (S.PENDING_CUSTOMER, S.OPEN),
            (S.ESCALATED, S.RESOLVED),
            (S.RESOLVED, S.OPEN),
            (S.RESOLVED, S.CLOSED),
        ],
    )
    def test_allowed(self, current: TicketStatus, target: TicketStatus) -> None:
        assert can_transition(current, target)
        assert_transition(current, target)

    @pytest.mark.parametrize(
        ("current", "target"),
        [(S.CLOSED, S.OPEN), (S.OPEN, S.CLOSED), (S.RESOLVED, S.ESCALATED)],
    )
    def test_rejected_with_allowed_targets_in_error(
        self, current: TicketStatus, target: TicketStatus
    ) -> None:
        with pytest.raises(InvalidTransitionError) as exc_info:
            assert_transition(current, target)
        assert exc_info.value.extra["allowed"] == sorted(s.value for s in TRANSITIONS[current])

    def test_same_status_is_a_no_op(self) -> None:
        assert_transition(S.CLOSED, S.CLOSED)

    def test_closed_is_terminal(self) -> None:
        assert allowed_next(S.CLOSED) == []


class TestSla:
    created = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)

    @pytest.mark.parametrize(
        ("priority", "hours"),
        [
            (TicketPriority.URGENT, 1),
            (TicketPriority.HIGH, 4),
            (TicketPriority.MEDIUM, 24),
            (TicketPriority.LOW, 72),
        ],
    )
    def test_due_at(self, priority: TicketPriority, hours: int) -> None:
        assert sla.sla_due_at(self.created, priority) == self.created + timedelta(hours=hours)

    def test_open_ticket_breaches_after_due(self) -> None:
        due = self.created + timedelta(hours=1)
        assert not sla.is_breached(S.OPEN, due, due)
        assert sla.is_breached(S.OPEN, due, due + timedelta(seconds=1))

    def test_resolved_ticket_judged_on_resolution_time_not_now(self) -> None:
        due = self.created + timedelta(hours=1)
        far_future = due + timedelta(days=30)
        assert not sla.is_breached(S.RESOLVED, due, far_future, resolved_at=due)
        assert sla.is_breached(S.RESOLVED, due, far_future, resolved_at=due + timedelta(minutes=1))
