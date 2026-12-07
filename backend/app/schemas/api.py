"""HTTP request/response models (the public API contract).

Kept separate from ORM models so the database schema can evolve without
breaking clients, and so the OpenAPI document is exactly what clients get.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.enums import (
    AgentAction,
    EventType,
    HandoffStatus,
    RunStatus,
    Specialist,
    StepStatus,
    TicketCategory,
    TicketPriority,
    TicketStatus,
)

_EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @field_validator("*")
    @classmethod
    def _no_nul_bytes(cls, value: object) -> object:
        # Postgres TEXT and JSONB cannot store U+0000; reject it at the edge
        # rather than fail later inside a worker transaction.
        if isinstance(value, str) and "\x00" in value:
            raise ValueError("must not contain NUL characters")
        return value


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Tickets -----------------------------------------------------------------


class TicketCreate(_In):
    subject: str = Field(min_length=3, max_length=200)
    message: str = Field(min_length=1, max_length=10_000)
    category: TicketCategory
    priority: TicketPriority = TicketPriority.MEDIUM
    requester_email: str | None = Field(default=None, max_length=320, pattern=_EMAIL_PATTERN)


class TicketUpdate(_In):
    subject: str | None = Field(default=None, min_length=3, max_length=200)
    category: TicketCategory | None = None
    priority: TicketPriority | None = None
    status: TicketStatus | None = None
    resolution_summary: str | None = Field(default=None, max_length=5_000)
    note: str | None = Field(default=None, max_length=2_000, description="Audit-log comment")

    @field_validator("subject", "category", "priority", "status")
    @classmethod
    def _not_null(cls, value: object) -> object:
        # Absent means "leave unchanged"; explicit null is a client bug.
        if value is None:
            raise ValueError("may be omitted but not null")
        return value


class AssignmentIn(_In):
    assignee: str | None = Field(max_length=100, description="Null to unassign")


class TicketOut(_Out):
    id: int
    subject: str
    message: str
    category: TicketCategory
    priority: TicketPriority
    status: TicketStatus
    requester_email: str | None
    assignee: str | None
    routed_to: Specialist | None
    resolution_summary: str | None
    sla_due_at: datetime
    sla_breached: bool
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime
    version: int
    allowed_transitions: list[TicketStatus]


class TicketPage(BaseModel):
    items: list[TicketOut]
    next_cursor: str | None


# --- Runs ----------------------------------------------------------------------


class StepOut(_Out):
    seq: int
    name: str
    status: StepStatus
    started_at: datetime
    duration_ms: float
    input: Any | None
    output: Any | None
    error: str | None
    prompt_tokens: int
    completion_tokens: int


class RunOut(_Out):
    id: uuid.UUID
    ticket_id: int
    status: RunStatus
    requested_by: str
    attempts: int
    max_attempts: int
    route: Specialist | None
    route_confidence: float | None
    proposed_action: AgentAction | None
    final_action: AgentAction | None
    action_confidence: float | None
    guardrails_triggered: list[str]
    customer_reply: str | None
    internal_note: str | None
    error: str | None
    prompt_tokens: int
    completion_tokens: int
    cost_usd: Decimal
    latency_ms: float | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class RunDetail(RunOut):
    steps: list[StepOut]


# --- Handoffs & events -------------------------------------------------------------


class HandoffOut(_Out):
    id: int
    ticket_id: int
    run_id: uuid.UUID | None
    from_actor: str
    reason: str
    status: HandoffStatus
    accepted_by: str | None
    created_at: datetime
    accepted_at: datetime | None


class EventOut(_Out):
    id: int
    ticket_id: int
    type: EventType
    actor: str
    data: dict[str, Any]
    note: str | None
    created_at: datetime


# --- Stats -------------------------------------------------------------------------


class RunStats(BaseModel):
    total: int
    succeeded: int
    failed: int
    in_flight: int
    automation_rate: float | None = Field(description="Share of succeeded runs that resolved")
    escalation_rate: float | None
    guardrail_override_rate: float | None
    latency_p50_ms: float | None
    latency_p95_ms: float | None
    total_cost_usd: Decimal
    top_guardrails: dict[str, int]


class Stats(BaseModel):
    tickets_by_status: dict[TicketStatus, int]
    open_sla_breached: int
    pending_handoffs: int
    runs: RunStats
