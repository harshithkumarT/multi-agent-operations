from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import DbSession
from app.core.security import Operator, Viewer
from app.domain.enums import HandoffStatus
from app.schemas.api import HandoffOut, RunDetail, Stats
from app.services import handoffs, runs, stats

router = APIRouter(tags=["operations"])


@router.get("/runs/{run_id}", response_model=RunDetail)
def get_run(run_id: uuid.UUID, db: DbSession, _: Viewer) -> RunDetail:
    return RunDetail.model_validate(runs.get_run(db, run_id))


@router.get("/handoffs", response_model=list[HandoffOut])
def handoff_queue(
    db: DbSession,
    _: Viewer,
    status: HandoffStatus | None = HandoffStatus.PENDING,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[HandoffOut]:
    """The human escalation queue, oldest first."""
    return [HandoffOut.model_validate(h) for h in handoffs.list_queue(db, status, limit)]


@router.post("/handoffs/{handoff_id}/accept", response_model=HandoffOut)
def accept_handoff(handoff_id: int, db: DbSession, principal: Operator) -> HandoffOut:
    return HandoffOut.model_validate(handoffs.accept(db, handoff_id, principal.name))


@router.get("/stats", response_model=Stats)
def get_stats(db: DbSession, _: Viewer) -> Stats:
    return stats.compute(db)
