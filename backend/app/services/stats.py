"""Operational metrics for the dashboard.

Aggregations run in the database; only the latency sample (bounded to the most
recent runs) is pulled into Python to compute percentiles portably.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from sqlalchemy import Row, func, select
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.domain.enums import AgentAction, HandoffStatus, RunStatus, TicketStatus
from app.models import AgentRun, Handoff, Ticket
from app.schemas.api import RunStats, Stats

_LATENCY_SAMPLE = 1_000


def _percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(pct / 100 * (len(ordered) - 1))))
    return round(ordered[index], 1)


def _counts(rows: Iterable[Row[Any]]) -> dict[Any, int]:
    """GROUP BY (key, count) rows -> {key: count}."""
    return {row[0]: int(row[1]) for row in rows}


def _ratio(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def compute(db: Session) -> Stats:
    by_status = _counts(db.execute(select(Ticket.status, func.count()).group_by(Ticket.status)))
    open_breached = db.scalar(
        select(func.count())
        .select_from(Ticket)
        .where(
            Ticket.status.notin_([TicketStatus.RESOLVED, TicketStatus.CLOSED]),
            Ticket.sla_due_at < utcnow(),
        )
    )
    pending_handoffs = db.scalar(
        select(func.count()).select_from(Handoff).where(Handoff.status == HandoffStatus.PENDING)
    )

    runs_by_status = _counts(
        db.execute(select(AgentRun.status, func.count()).group_by(AgentRun.status))
    )
    succeeded = runs_by_status.get(RunStatus.SUCCEEDED, 0)
    final_actions = _counts(
        db.execute(
            select(AgentRun.final_action, func.count())
            .where(AgentRun.status == RunStatus.SUCCEEDED)
            .group_by(AgentRun.final_action)
        )
    )
    overridden = db.scalar(
        select(func.count())
        .select_from(AgentRun)
        .where(
            AgentRun.status == RunStatus.SUCCEEDED,
            AgentRun.proposed_action != AgentRun.final_action,
        )
    )
    recent = db.execute(
        select(AgentRun.latency_ms, AgentRun.guardrails_triggered)
        .where(AgentRun.status == RunStatus.SUCCEEDED)
        .order_by(AgentRun.finished_at.desc())
        .limit(_LATENCY_SAMPLE)
    ).all()
    latencies = [row.latency_ms for row in recent if row.latency_ms is not None]
    guardrails = Counter(rule for row in recent for rule in (row.guardrails_triggered or []))
    total_cost = db.scalar(select(func.coalesce(func.sum(AgentRun.cost_usd), 0)))

    return Stats(
        tickets_by_status={status: by_status.get(status, 0) for status in TicketStatus},
        open_sla_breached=open_breached or 0,
        pending_handoffs=pending_handoffs or 0,
        runs=RunStats(
            total=sum(runs_by_status.values()),
            succeeded=succeeded,
            failed=runs_by_status.get(RunStatus.FAILED, 0),
            in_flight=runs_by_status.get(RunStatus.QUEUED, 0)
            + runs_by_status.get(RunStatus.RUNNING, 0),
            automation_rate=_ratio(final_actions.get(AgentAction.RESOLVE, 0), succeeded),
            escalation_rate=_ratio(final_actions.get(AgentAction.ESCALATE, 0), succeeded),
            guardrail_override_rate=_ratio(overridden or 0, succeeded),
            latency_p50_ms=_percentile(latencies, 50),
            latency_p95_ms=_percentile(latencies, 95),
            total_cost_usd=Decimal(str(total_cost or 0)).quantize(Decimal("0.000001")),
            top_guardrails=dict(guardrails.most_common(5)),
        ),
    )
