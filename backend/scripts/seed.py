"""Load demo tickets and process them so the dashboard has realistic data.

    python -m scripts.seed            # uses DATABASE_URL and LLM_PROVIDER
    python -m scripts.seed --no-run   # tickets only

Idempotent: does nothing if tickets already exist (use --force to add anyway).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from sqlalchemy import func, select

from app.core.config import get_settings
from app.db.session import session_scope
from app.domain.enums import TicketCategory, TicketPriority
from app.models import Ticket
from app.schemas.api import TicketCreate
from app.services import runs, tickets
from app.worker import Worker

DATASET = Path(__file__).resolve().parents[1] / "evals" / "dataset.jsonl"
SEED_ACTOR = "seed-script"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-run", action="store_true", help="Create tickets only")
    parser.add_argument("--force", action="store_true", help="Seed even if data exists")
    args = parser.parse_args()
    settings = get_settings()

    with session_scope() as db:
        existing = db.scalar(select(func.count()).select_from(Ticket)) or 0
        if existing and not args.force:
            print(f"{existing} tickets already present; skipping (use --force).")
            return

        cases = [json.loads(line) for line in DATASET.read_text("utf-8").splitlines() if line]
        created = [
            tickets.create_ticket(
                db,
                TicketCreate(
                    subject=case["subject"],
                    message=case["message"],
                    category=TicketCategory(case["category_hint"]),
                    priority=TicketPriority(case["priority"]),
                ),
                SEED_ACTOR,
            )
            for case in cases
        ]
        print(f"Created {len(created)} tickets.")
        if args.no_run:
            return
        # Leave a few tickets untouched so the queue view is not empty.
        for ticket in created[:-5]:
            runs.request_run(db, ticket.id, SEED_ACTOR, f"seed-{ticket.id}", settings)

    processed = Worker(settings).drain()
    print(f"Processed {processed} agent runs.")


if __name__ == "__main__":
    main()
