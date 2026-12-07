from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONType, UTCDateTime, str_enum, utcnow
from app.domain.enums import AgentAction, RunStatus, Specialist, StepStatus


class AgentRun(Base):
    """One execution of the agent pipeline against a ticket.

    Runs double as the job queue: the worker claims `queued` rows with
    `SELECT ... FOR UPDATE SKIP LOCKED`, holds a lease while working, and the
    row records the outcome. See docs/adr/0002-postgres-job-queue.md.
    """

    __tablename__ = "agent_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"))
    status: Mapped[RunStatus] = mapped_column(
        str_enum(RunStatus, "run_status"), default=RunStatus.QUEUED
    )
    requested_by: Mapped[str] = mapped_column(String(100))
    idempotency_key: Mapped[str | None] = mapped_column(String(100))

    # --- Queue bookkeeping --------------------------------------------------
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer)
    available_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    lease_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    worker_id: Mapped[str | None] = mapped_column(String(100))

    # --- Outcome ------------------------------------------------------------
    route: Mapped[Specialist | None] = mapped_column(str_enum(Specialist, "route"))
    route_confidence: Mapped[float | None] = mapped_column(Float)
    proposed_action: Mapped[AgentAction | None] = mapped_column(
        str_enum(AgentAction, "proposed_action")
    )
    final_action: Mapped[AgentAction | None] = mapped_column(str_enum(AgentAction, "final_action"))
    action_confidence: Mapped[float | None] = mapped_column(Float)
    guardrails_triggered: Mapped[list[str]] = mapped_column(JSONType, default=list)
    customer_reply: Mapped[str | None] = mapped_column(Text)
    internal_note: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)

    # --- Cost & latency -----------------------------------------------------
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 6), default=Decimal("0"))
    latency_ms: Mapped[float | None] = mapped_column(Float)

    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    steps: Mapped[list[RunStep]] = relationship(
        back_populates="run",
        order_by="RunStep.seq",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __table_args__ = (
        UniqueConstraint("ticket_id", "idempotency_key", name="uq_agent_runs_idempotency"),
        # At most one in-flight run per ticket, enforced by the database rather
        # than by a racy check-then-insert in application code.
        Index(
            "uq_agent_runs_one_active_per_ticket",
            "ticket_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running')"),
            sqlite_where=text("status IN ('queued', 'running')"),
        ),
        # Worker claim query.
        Index("ix_agent_runs_status_available_at", "status", "available_at"),
        Index("ix_agent_runs_ticket_id_created_at", "ticket_id", "created_at"),
    )


class RunStep(Base):
    """A single traced step of a run (router call, guardrail check, ...)."""

    __tablename__ = "run_steps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_runs.id", ondelete="CASCADE"))
    seq: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(50))
    status: Mapped[StepStatus] = mapped_column(str_enum(StepStatus, "step_status"))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime())
    duration_ms: Mapped[float] = mapped_column(Float)
    input: Mapped[Any | None] = mapped_column(JSONType)
    output: Mapped[Any | None] = mapped_column(JSONType)
    error: Mapped[str | None] = mapped_column(Text)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)

    run: Mapped[AgentRun] = relationship(back_populates="steps")

    __table_args__ = (UniqueConstraint("run_id", "seq", name="uq_run_steps_run_id_seq"),)
