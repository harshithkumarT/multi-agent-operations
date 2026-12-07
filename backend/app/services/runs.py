"""Agent run lifecycle: request -> claim -> execute -> finalise.

Guarantees
----------
* Idempotent requests: the same `Idempotency-Key` for a ticket returns the
  original run instead of starting a second one.
* One in-flight run per ticket, enforced by a partial unique index.
* At-least-once execution with fencing: a worker only finalises a run it still
  holds the lease on, so a slow worker whose lease expired cannot overwrite the
  result of the worker that took over.
* No DB transaction is held open across model calls.
* Fail safe: when a run exhausts its retries the ticket is escalated to a human,
  never left silently stuck.
"""

from __future__ import annotations

import logging
import random
import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.agents.contracts import TicketSnapshot
from app.agents.llm import LLMError
from app.agents.pipeline import AgentPipeline, PipelineError, PipelineResult, Tracer
from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError
from app.core.logging import run_id_var
from app.core.metrics import AGENT_RUN_LATENCY, AGENT_RUNS, GUARDRAIL_TRIGGERS, LLM_TOKENS
from app.db.base import utcnow
from app.db.session import session_scope
from app.domain.enums import AgentAction, EventType, HandoffStatus, RunStatus, TicketStatus
from app.domain.state_machine import ACTION_TO_STATUS, AGENT_WORKABLE
from app.models import AgentRun, Handoff, RunStep, Ticket
from app.services.tickets import apply_status, get_ticket, record_event

logger = logging.getLogger(__name__)

PIPELINE_ACTOR = "agent-pipeline"
_MAX_ERROR_CHARS = 500


# --- Request -----------------------------------------------------------------


def request_run(
    db: Session,
    ticket_id: int,
    actor: str,
    idempotency_key: str | None,
    settings: Settings,
) -> tuple[AgentRun, bool]:
    """Queue a run. Returns (run, created)."""
    # "" would be stored and collide with itself forever; treat it as absent.
    idempotency_key = idempotency_key or None
    ticket = get_ticket(db, ticket_id)

    if idempotency_key:
        existing = _find_by_key(db, ticket_id, idempotency_key)
        if existing is not None:
            return existing, False

    if ticket.status not in AGENT_WORKABLE:
        raise ConflictError(
            f"Ticket is '{ticket.status}'; the agent only works open or pending tickets",
            ticket_status=ticket.status.value,
        )

    run = AgentRun(
        ticket_id=ticket_id,
        requested_by=actor,
        idempotency_key=idempotency_key,
        max_attempts=settings.run_max_attempts,
        status=RunStatus.QUEUED,
        available_at=utcnow(),
        guardrails_triggered=[],
    )
    db.add(run)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        # Either a concurrent request with the same key won the race, or another
        # run is already in flight for this ticket.
        if idempotency_key and (existing := _find_by_key(db, ticket_id, idempotency_key)):
            return existing, False
        active = db.scalars(
            select(AgentRun.id).where(
                AgentRun.ticket_id == ticket_id,
                AgentRun.status.in_([RunStatus.QUEUED, RunStatus.RUNNING]),
            )
        ).first()
        raise ConflictError(
            "A run is already in progress for this ticket",
            active_run_id=str(active) if active else None,
        ) from None

    record_event(db, ticket_id, EventType.RUN_REQUESTED, actor, {"run_id": str(run.id)})
    db.commit()
    return run, True


def _find_by_key(db: Session, ticket_id: int, key: str) -> AgentRun | None:
    return db.scalars(
        select(AgentRun).where(AgentRun.ticket_id == ticket_id, AgentRun.idempotency_key == key)
    ).one_or_none()


def get_run(db: Session, run_id: uuid.UUID) -> AgentRun:
    run = db.scalars(
        select(AgentRun).where(AgentRun.id == run_id).options(selectinload(AgentRun.steps))
    ).one_or_none()
    if run is None:
        raise NotFoundError(f"Run {run_id} not found")
    return run


def list_runs(db: Session, ticket_id: int) -> list[AgentRun]:
    get_ticket(db, ticket_id)
    stmt = (
        select(AgentRun).where(AgentRun.ticket_id == ticket_id).order_by(AgentRun.created_at.desc())
    )
    return list(db.scalars(stmt))


# --- Claim -------------------------------------------------------------------


def claim_next(db: Session, worker_id: str, settings: Settings) -> uuid.UUID | None:
    """Atomically take the next due run.

    `SKIP LOCKED` lets many workers poll the same table without blocking on, or
    double-claiming, each other's rows. Runs whose lease expired (worker crashed
    mid-run) are eligible again - unless they have used up their attempts, in
    which case they are failed and escalated here. Without that check a run that
    crashes its worker every time would be reclaimed forever, and the
    one-active-run index would block the ticket from ever being worked again.
    """
    while True:
        now = utcnow()
        stmt = (
            select(AgentRun)
            .where(
                or_(
                    (AgentRun.status == RunStatus.QUEUED) & (AgentRun.available_at <= now),
                    (AgentRun.status == RunStatus.RUNNING) & (AgentRun.lease_expires_at < now),
                )
            )
            .order_by(AgentRun.available_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        run = db.scalars(stmt).first()
        if run is None:
            return None
        if run.status is RunStatus.RUNNING and run.attempts >= run.max_attempts:
            run.error = run.error or "Lease expired on final attempt (worker crashed or hung)"
            _fail_and_escalate(db, run, now)
            db.commit()
            continue
        run.status = RunStatus.RUNNING
        run.attempts += 1
        run.worker_id = worker_id
        run.lease_expires_at = now + timedelta(seconds=settings.run_lease_seconds)
        run.started_at = run.started_at or now
        db.commit()
        return run.id


# --- Execute -----------------------------------------------------------------


def execute(run_id: uuid.UUID, worker_id: str, pipeline: AgentPipeline, settings: Settings) -> None:
    token = run_id_var.set(str(run_id))
    try:
        with session_scope() as db:
            run = db.get(AgentRun, run_id)
            if run is None or run.status is not RunStatus.RUNNING or run.worker_id != worker_id:
                return
            ticket = db.get(Ticket, run.ticket_id)
            if ticket is None:  # deleted between claim and execute (FK cascades the run)
                return
            snapshot = TicketSnapshot(
                id=ticket.id,
                subject=ticket.subject,
                message=ticket.message,
                category=ticket.category,
                priority=ticket.priority,
                status=ticket.status,
            )
            started_at = run.started_at or utcnow()

        tracer = Tracer()
        try:
            result = pipeline.run(snapshot, tracer)
        except PipelineError as exc:
            _record_failure(run_id, worker_id, exc, settings)
            return
        try:
            _finalise(run_id, worker_id, result, tracer, settings, started_at)
        except Exception as exc:
            # A bug or a database rejection while persisting must still end in
            # a terminal state, not a run that is silently retried forever.
            logger.exception("finalise failed")
            _record_failure(run_id, worker_id, PipelineError(exc, tracer), settings)
    finally:
        run_id_var.reset(token)


def _lock_owned_run(db: Session, run_id: uuid.UUID, worker_id: str) -> AgentRun | None:
    run = db.scalars(select(AgentRun).where(AgentRun.id == run_id).with_for_update()).one_or_none()
    if run is None or run.status is not RunStatus.RUNNING or run.worker_id != worker_id:
        logger.warning("lost lease before finalising; discarding result")
        return None
    return run


def _replace_steps(db: Session, run: AgentRun, tracer: Tracer) -> None:
    # Only the latest attempt's trace is kept; earlier attempts are summarised
    # by `attempts` and `error`.
    db.execute(delete(RunStep).where(RunStep.run_id == run.id))
    for step in tracer.steps:
        db.add(
            RunStep(
                run_id=run.id,
                seq=step.seq,
                name=step.name,
                status=step.status,
                started_at=step.started_at,
                duration_ms=step.duration_ms,
                input=step.input,
                output=step.output,
                error=step.error,
                prompt_tokens=step.usage.prompt_tokens,
                completion_tokens=step.usage.completion_tokens,
            )
        )


def _account_usage(run: AgentRun, tracer: Tracer, model: str, settings: Settings) -> None:
    usage = tracer.usage
    run.prompt_tokens += usage.prompt_tokens
    run.completion_tokens += usage.completion_tokens
    run.cost_usd = Decimal(run.cost_usd or 0) + Decimal(
        usage.prompt_tokens * settings.llm_input_cost_per_mtok
        + usage.completion_tokens * settings.llm_output_cost_per_mtok
    ) / Decimal(1_000_000)
    LLM_TOKENS.labels(model, "prompt").inc(usage.prompt_tokens)
    LLM_TOKENS.labels(model, "completion").inc(usage.completion_tokens)


def _finalise(
    run_id: uuid.UUID,
    worker_id: str,
    result: PipelineResult,
    tracer: Tracer,
    settings: Settings,
    started_at: datetime,
) -> None:
    with session_scope() as db:
        run = _lock_owned_run(db, run_id, worker_id)
        if run is None:
            return
        now = utcnow()
        verdict = result.verdict
        _replace_steps(db, run, tracer)
        _account_usage(run, tracer, result.model, settings)

        run.route = result.routing.route
        run.route_confidence = result.routing.confidence
        run.proposed_action = verdict.proposed
        run.final_action = verdict.final
        run.action_confidence = result.decision.confidence
        run.guardrails_triggered = [hit.rule for hit in verdict.hits]
        run.customer_reply = (
            result.decision.customer_reply if verdict.final is not AgentAction.ESCALATE else None
        )
        run.internal_note = result.decision.internal_note
        run.status = RunStatus.SUCCEEDED
        run.finished_at = now
        run.lease_expires_at = None
        run.error = None
        run.latency_ms = round((now - started_at).total_seconds() * 1000, 1)

        ticket = get_ticket(db, run.ticket_id, for_update=True)
        applied = ticket.status in AGENT_WORKABLE
        if applied:
            previous = ticket.status
            target = ACTION_TO_STATUS[verdict.final]
            apply_status(ticket, target, now)
            ticket.routed_to = result.routing.route
            if verdict.final is AgentAction.RESOLVE:
                ticket.resolution_summary = result.decision.internal_note
            if previous != target:
                record_event(
                    db,
                    ticket.id,
                    EventType.STATUS_CHANGED,
                    PIPELINE_ACTOR,
                    {"from": previous.value, "to": target.value, "run_id": str(run.id)},
                )
            if verdict.final is AgentAction.ESCALATE:
                reasons = "; ".join(h.reason for h in verdict.hits) or result.decision.internal_note
                _open_handoff(db, ticket, run, reason=reasons)
        # else: a human changed the ticket while the model was thinking. Their
        # decision wins; the run is kept for the record but not applied.

        record_event(
            db,
            ticket.id,
            EventType.RUN_COMPLETED,
            PIPELINE_ACTOR,
            {
                "run_id": str(run.id),
                "route": result.routing.route.value,
                "proposed": verdict.proposed.value,
                "final": verdict.final.value,
                "guardrails": run.guardrails_triggered,
                "applied": applied,
            },
        )

        AGENT_RUNS.labels(verdict.final.value, result.routing.route.value).inc()
        AGENT_RUN_LATENCY.observe(run.latency_ms / 1000)
        for hit in verdict.hits:
            GUARDRAIL_TRIGGERS.labels(hit.rule).inc()


def _record_failure(
    run_id: uuid.UUID,
    worker_id: str,
    exc: PipelineError,
    settings: Settings,
) -> None:
    try:
        _write_failure(run_id, worker_id, exc, settings, with_trace=True)
    except Exception:
        # The trace itself may be what the database rejects; the run must still
        # reach a terminal state, so retry once without it.
        logger.exception("could not persist failure trace; recording failure without it")
        _write_failure(run_id, worker_id, exc, settings, with_trace=False)


def _write_failure(
    run_id: uuid.UUID,
    worker_id: str,
    exc: PipelineError,
    settings: Settings,
    *,
    with_trace: bool,
) -> None:
    cause = exc.cause
    transient = isinstance(cause, LLMError) and cause.transient
    with session_scope() as db:
        run = _lock_owned_run(db, run_id, worker_id)
        if run is None:
            return
        now = utcnow()
        if with_trace:
            _replace_steps(db, run, exc.tracer)
        _account_usage(run, exc.tracer, "unknown", settings)
        # Bounded: provider error text can be long and is shown to viewers.
        run.error = f"{type(cause).__name__}: {cause}"[:_MAX_ERROR_CHARS]
        run.lease_expires_at = None

        if transient and run.attempts < run.max_attempts:
            # Exponential backoff with full jitter.
            ceiling = settings.run_retry_base_seconds * (2 ** (run.attempts - 1))
            run.status = RunStatus.QUEUED
            run.available_at = now + timedelta(seconds=random.uniform(0, ceiling))  # noqa: S311 - jitter
            logger.warning(
                "run attempt failed; retrying",
                extra={"attempt": run.attempts, "error": run.error},
            )
            return

        _fail_and_escalate(db, run, now)


def _fail_and_escalate(db: Session, run: AgentRun, now: datetime) -> None:
    """Terminal failure: mark the run failed and hand the ticket to a human."""
    run.status = RunStatus.FAILED
    run.finished_at = now
    run.lease_expires_at = None
    logger.error("run failed permanently", extra={"attempts": run.attempts, "error": run.error})
    AGENT_RUNS.labels("failed", "none").inc()

    ticket = get_ticket(db, run.ticket_id, for_update=True)
    record_event(
        db,
        ticket.id,
        EventType.RUN_FAILED,
        PIPELINE_ACTOR,
        {"run_id": str(run.id), "attempts": run.attempts, "error": run.error},
    )
    if ticket.status in AGENT_WORKABLE:
        previous = ticket.status
        apply_status(ticket, TicketStatus.ESCALATED, now)
        record_event(
            db,
            ticket.id,
            EventType.STATUS_CHANGED,
            PIPELINE_ACTOR,
            {"from": previous.value, "to": TicketStatus.ESCALATED.value, "run_id": str(run.id)},
        )
        _open_handoff(db, ticket, run, reason=f"Automation failed: {run.error}")


def _open_handoff(db: Session, ticket: Ticket, run: AgentRun, *, reason: str) -> None:
    handoff = Handoff(
        ticket_id=ticket.id,
        run_id=run.id,
        from_actor=PIPELINE_ACTOR,
        reason=reason[:2000],
        status=HandoffStatus.PENDING,
    )
    db.add(handoff)
    db.flush()
    record_event(
        db,
        ticket.id,
        EventType.HANDOFF_CREATED,
        PIPELINE_ACTOR,
        {"handoff_id": handoff.id, "run_id": str(run.id)},
        reason[:500],
    )


def queue_depth(db: Session) -> int:
    return (
        db.scalar(
            select(func.count()).select_from(AgentRun).where(AgentRun.status == RunStatus.QUEUED)
        )
        or 0
    )
