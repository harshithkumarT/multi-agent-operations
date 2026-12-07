import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { EventTimeline } from "../../components/activity/EventTimeline";
import { HandoffList } from "../../components/activity/HandoffList";
import { RunAgentButton } from "../../components/runs/RunAgentButton";
import { RunHistory } from "../../components/runs/RunHistory";
import { RunSummary } from "../../components/runs/RunSummary";
import { TicketActions } from "../../components/tickets/TicketActions";
import { PriorityBadge, SlaBadge, StatusBadge } from "../../components/ui/Badge";
import { Card, EmptyState, Field, PageHeader } from "../../components/ui/Card";
import { formatDateTime, formatRelative, humanize } from "../../lib/format";
import { serverApi } from "../../lib/server-api";

type Params = { params: Promise<{ id: string }> };

function parseId(raw: string): number {
  const id = Number(raw);
  if (!Number.isInteger(id) || id <= 0) notFound();
  return id;
}

export async function generateMetadata({ params }: Params): Promise<Metadata> {
  return { title: `Ticket #${(await params).id}` };
}

export default async function TicketPage({ params }: Params) {
  const id = parseId((await params).id);
  const [ticket, runs, events, handoffs] = await Promise.all([
    serverApi.ticket(id),
    serverApi.ticketRuns(id),
    serverApi.ticketEvents(id),
    serverApi.ticketHandoffs(id),
  ]);
  const latest = runs[0];
  const agentCanWork = ticket.status === "open" || ticket.status === "pending_customer";

  return (
    <>
      <PageHeader
        title={ticket.subject}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <span>#{ticket.id}</span>
            <StatusBadge status={ticket.status} />
            <PriorityBadge priority={ticket.priority} />
            <SlaBadge breached={ticket.sla_breached} />
          </span>
        }
        actions={<RunAgentButton ticketId={ticket.id} disabled={!agentCanWork} />}
      />

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Card title="Message">
            <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-800">
              {ticket.message}
            </p>
            {ticket.resolution_summary && (
              <div className="mt-4 rounded-md bg-emerald-50 p-3 text-sm text-emerald-800">
                <span className="font-medium">Resolution: </span>
                {ticket.resolution_summary}
              </div>
            )}
          </Card>

          <Card title="Latest agent run">
            {latest ? (
              <RunSummary run={latest} />
            ) : (
              <EmptyState>
                {agentCanWork
                  ? "Run the agent to route and triage this ticket."
                  : "The agent only works open or pending tickets."}
              </EmptyState>
            )}
          </Card>

          <Card title="Escalations">
            <HandoffList handoffs={handoffs} />
          </Card>

          <Card title="Activity">
            <EventTimeline events={events} />
          </Card>
        </div>

        <div className="space-y-6">
          <Card title="Details">
            <dl className="grid grid-cols-2 gap-4">
              <Field label="Category">{humanize(ticket.category)}</Field>
              <Field label="Routed to">{ticket.routed_to ? humanize(ticket.routed_to) : "—"}</Field>
              <Field label="Assignee">{ticket.assignee ?? "Unassigned"}</Field>
              <Field label="Requester">{ticket.requester_email ?? "—"}</Field>
              <Field label="SLA due">
                {formatDateTime(ticket.sla_due_at)}
                <span className="block text-xs text-slate-500">
                  {formatRelative(ticket.sla_due_at)}
                </span>
              </Field>
              <Field label="Created">{formatDateTime(ticket.created_at)}</Field>
              <Field label="Resolved">{formatDateTime(ticket.resolved_at)}</Field>
              <Field label="Version">{ticket.version}</Field>
            </dl>
          </Card>

          <Card title="Actions">
            <TicketActions key={ticket.version} ticket={ticket} />
          </Card>

          <Card title="Run history">
            <RunHistory runs={runs} />
          </Card>
        </div>
      </div>
    </>
  );
}
