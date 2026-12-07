"""Initial v2 schema: tickets, agent runs (job queue + trace), handoffs, audit events.

Revision ID: 0001
Revises: 
Create Date: 2026-12-06 11:51:36.232028
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db.base
from sqlalchemy.dialects import postgresql

revision: str = '0001'
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('tickets',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('subject', sa.String(length=200), nullable=False),
    sa.Column('message', sa.Text(), nullable=False),
    sa.Column('category', sa.Enum('billing', 'order', 'support', name='category', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('priority', sa.Enum('low', 'medium', 'high', 'urgent', name='priority', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('status', sa.Enum('open', 'pending_customer', 'escalated', 'resolved', 'closed', name='status', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('requester_email', sa.String(length=320), nullable=True),
    sa.Column('assignee', sa.String(length=100), nullable=True),
    sa.Column('routed_to', sa.Enum('billing', 'order', 'support', name='routed_to', native_enum=False, create_constraint=True, length=32), nullable=True),
    sa.Column('resolution_summary', sa.Text(), nullable=True),
    sa.Column('sla_due_at', app.db.base.UTCDateTime(timezone=True), nullable=False),
    sa.Column('resolved_at', app.db.base.UTCDateTime(timezone=True), nullable=True),
    sa.Column('created_at', app.db.base.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', app.db.base.UTCDateTime(timezone=True), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_tickets'))
    )
    op.create_index('ix_tickets_created_at', 'tickets', ['created_at'], unique=False)
    op.create_index('ix_tickets_status_priority', 'tickets', ['status', 'priority'], unique=False)
    op.create_index('ix_tickets_status_sla_due_at', 'tickets', ['status', 'sla_due_at'], unique=False)

    op.create_table('agent_runs',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('ticket_id', sa.Integer(), nullable=False),
    sa.Column('status', sa.Enum('queued', 'running', 'succeeded', 'failed', name='run_status', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('requested_by', sa.String(length=100), nullable=False),
    sa.Column('idempotency_key', sa.String(length=100), nullable=True),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('max_attempts', sa.Integer(), nullable=False),
    sa.Column('available_at', app.db.base.UTCDateTime(timezone=True), nullable=False),
    sa.Column('lease_expires_at', app.db.base.UTCDateTime(timezone=True), nullable=True),
    sa.Column('worker_id', sa.String(length=100), nullable=True),
    sa.Column('route', sa.Enum('billing', 'order', 'support', name='route', native_enum=False, create_constraint=True, length=32), nullable=True),
    sa.Column('route_confidence', sa.Float(), nullable=True),
    sa.Column('proposed_action', sa.Enum('resolve', 'request_info', 'escalate', name='proposed_action', native_enum=False, create_constraint=True, length=32), nullable=True),
    sa.Column('final_action', sa.Enum('resolve', 'request_info', 'escalate', name='final_action', native_enum=False, create_constraint=True, length=32), nullable=True),
    sa.Column('action_confidence', sa.Float(), nullable=True),
    sa.Column('guardrails_triggered', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('customer_reply', sa.Text(), nullable=True),
    sa.Column('internal_note', sa.Text(), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('prompt_tokens', sa.Integer(), nullable=False),
    sa.Column('completion_tokens', sa.Integer(), nullable=False),
    sa.Column('cost_usd', sa.Numeric(precision=10, scale=6), nullable=False),
    sa.Column('latency_ms', sa.Float(), nullable=True),
    sa.Column('created_at', app.db.base.UTCDateTime(timezone=True), nullable=False),
    sa.Column('started_at', app.db.base.UTCDateTime(timezone=True), nullable=True),
    sa.Column('finished_at', app.db.base.UTCDateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['ticket_id'], ['tickets.id'], name=op.f('fk_agent_runs_ticket_id_tickets'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_agent_runs')),
    sa.UniqueConstraint('ticket_id', 'idempotency_key', name='uq_agent_runs_idempotency')
    )
    op.create_index('ix_agent_runs_status_available_at', 'agent_runs', ['status', 'available_at'], unique=False)
    op.create_index('ix_agent_runs_ticket_id_created_at', 'agent_runs', ['ticket_id', 'created_at'], unique=False)
    op.create_index('uq_agent_runs_one_active_per_ticket', 'agent_runs', ['ticket_id'], unique=True, postgresql_where=sa.text("status IN ('queued', 'running')"), sqlite_where=sa.text("status IN ('queued', 'running')"))

    op.create_table('ticket_events',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('ticket_id', sa.Integer(), nullable=False),
    sa.Column('type', sa.Enum('ticket.created', 'ticket.updated', 'ticket.status_changed', 'ticket.assigned', 'run.requested', 'run.completed', 'run.failed', 'handoff.created', 'handoff.accepted', name='event_type', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('actor', sa.String(length=100), nullable=False),
    sa.Column('data', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('created_at', app.db.base.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['ticket_id'], ['tickets.id'], name=op.f('fk_ticket_events_ticket_id_tickets'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_ticket_events'))
    )
    op.create_index('ix_ticket_events_ticket_id_id', 'ticket_events', ['ticket_id', 'id'], unique=False)

    op.create_table('handoffs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('ticket_id', sa.Integer(), nullable=False),
    sa.Column('run_id', sa.Uuid(), nullable=True),
    sa.Column('from_actor', sa.String(length=100), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('status', sa.Enum('pending', 'accepted', name='handoff_status', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('accepted_by', sa.String(length=100), nullable=True),
    sa.Column('created_at', app.db.base.UTCDateTime(timezone=True), nullable=False),
    sa.Column('accepted_at', app.db.base.UTCDateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['run_id'], ['agent_runs.id'], name=op.f('fk_handoffs_run_id_agent_runs'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['ticket_id'], ['tickets.id'], name=op.f('fk_handoffs_ticket_id_tickets'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_handoffs'))
    )
    op.create_index('ix_handoffs_status_created_at', 'handoffs', ['status', 'created_at'], unique=False)
    op.create_index('ix_handoffs_ticket_id', 'handoffs', ['ticket_id'], unique=False)

    op.create_table('run_steps',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('run_id', sa.Uuid(), nullable=False),
    sa.Column('seq', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=50), nullable=False),
    sa.Column('status', sa.Enum('ok', 'error', name='step_status', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('started_at', app.db.base.UTCDateTime(timezone=True), nullable=False),
    sa.Column('duration_ms', sa.Float(), nullable=False),
    sa.Column('input', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('output', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('prompt_tokens', sa.Integer(), nullable=False),
    sa.Column('completion_tokens', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['run_id'], ['agent_runs.id'], name=op.f('fk_run_steps_run_id_agent_runs'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_run_steps')),
    sa.UniqueConstraint('run_id', 'seq', name='uq_run_steps_run_id_seq')
    )


def downgrade() -> None:
    op.drop_table('run_steps')
    op.drop_index('ix_handoffs_ticket_id', table_name='handoffs')
    op.drop_index('ix_handoffs_status_created_at', table_name='handoffs')

    op.drop_table('handoffs')
    op.drop_index('ix_ticket_events_ticket_id_id', table_name='ticket_events')

    op.drop_table('ticket_events')
    op.drop_index('uq_agent_runs_one_active_per_ticket', table_name='agent_runs', postgresql_where=sa.text("status IN ('queued', 'running')"), sqlite_where=sa.text("status IN ('queued', 'running')"))
    op.drop_index('ix_agent_runs_ticket_id_created_at', table_name='agent_runs')
    op.drop_index('ix_agent_runs_status_available_at', table_name='agent_runs')

    op.drop_table('agent_runs')
    op.drop_index('ix_tickets_status_sla_due_at', table_name='tickets')
    op.drop_index('ix_tickets_status_priority', table_name='tickets')
    op.drop_index('ix_tickets_created_at', table_name='tickets')

    op.drop_table('tickets')
