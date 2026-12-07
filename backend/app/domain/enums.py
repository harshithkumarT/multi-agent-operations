from __future__ import annotations

from enum import StrEnum


class TicketCategory(StrEnum):
    BILLING = "billing"
    ORDER = "order"
    SUPPORT = "support"


class TicketPriority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class TicketStatus(StrEnum):
    OPEN = "open"
    PENDING_CUSTOMER = "pending_customer"
    ESCALATED = "escalated"
    RESOLVED = "resolved"
    CLOSED = "closed"


class Specialist(StrEnum):
    BILLING = "billing"
    ORDER = "order"
    SUPPORT = "support"


class AgentAction(StrEnum):
    """Actions a specialist may propose. The guardrails decide the final one."""

    RESOLVE = "resolve"
    REQUEST_INFO = "request_info"
    ESCALATE = "escalate"


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"

    @property
    def is_active(self) -> bool:
        return self in (RunStatus.QUEUED, RunStatus.RUNNING)


class StepStatus(StrEnum):
    OK = "ok"
    ERROR = "error"


class HandoffStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"


class EventType(StrEnum):
    CREATED = "ticket.created"
    UPDATED = "ticket.updated"
    STATUS_CHANGED = "ticket.status_changed"
    ASSIGNED = "ticket.assigned"
    RUN_REQUESTED = "run.requested"
    RUN_COMPLETED = "run.completed"
    RUN_FAILED = "run.failed"
    HANDOFF_CREATED = "handoff.created"
    HANDOFF_ACCEPTED = "handoff.accepted"
