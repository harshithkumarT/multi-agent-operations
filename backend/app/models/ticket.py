from __future__ import annotations

from datetime import datetime

from sqlalchemy import Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UTCDateTime, str_enum, utcnow
from app.domain.enums import Specialist, TicketCategory, TicketPriority, TicketStatus


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    subject: Mapped[str] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(Text)
    category: Mapped[TicketCategory] = mapped_column(str_enum(TicketCategory, "category"))
    priority: Mapped[TicketPriority] = mapped_column(str_enum(TicketPriority, "priority"))
    status: Mapped[TicketStatus] = mapped_column(
        str_enum(TicketStatus, "status"), default=TicketStatus.OPEN
    )
    requester_email: Mapped[str | None] = mapped_column(String(320))

    # Human owner. Null while the ticket is with the automated pipeline.
    assignee: Mapped[str | None] = mapped_column(String(100))
    # Specialist the router chose on the most recent run.
    routed_to: Mapped[Specialist | None] = mapped_column(str_enum(Specialist, "routed_to"))
    resolution_summary: Mapped[str | None] = mapped_column(Text)

    sla_due_at: Mapped[datetime] = mapped_column(UTCDateTime())
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)

    # Optimistic concurrency control. SQLAlchemy adds `WHERE version = :old`
    # to every UPDATE and raises StaleDataError if another writer got there first.
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    __mapper_args__ = {"version_id_col": version}
    __table_args__ = (
        # Queue views: "open tickets by priority", "breaching soon".
        Index("ix_tickets_status_priority", "status", "priority"),
        Index("ix_tickets_status_sla_due_at", "status", "sla_due_at"),
        Index("ix_tickets_created_at", "created_at"),
    )
