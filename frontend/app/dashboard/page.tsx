import type { Metadata } from "next";
import Link from "next/link";

import { TicketTable } from "../components/tickets/TicketTable";
import { Badge } from "../components/ui/Badge";
import { ButtonLink } from "../components/ui/Button";
import { Card, EmptyState, PageHeader } from "../components/ui/Card";
import { StatTile } from "../components/ui/StatTile";
import { formatMs, formatPercent, formatUsd, humanize } from "../lib/format";
import { serverApi } from "../lib/server-api";
import { TICKET_STATUSES } from "../types/api";

export const metadata: Metadata = { title: "Dashboard" };

export default async function DashboardPage() {
  const [stats, recent] = await Promise.all([
    serverApi.stats(),
    serverApi.tickets(new URLSearchParams({ limit: "8" })),
  ]);
  const { runs } = stats;
  const totalTickets = TICKET_STATUSES.reduce((sum, s) => sum + stats.tickets_by_status[s], 0);
  const guardrails = Object.entries(runs.top_guardrails);

  return (
    <>
      <PageHeader
        title="Dashboard"
        subtitle="How much the agent pipeline resolves on its own, and what still needs people."
        actions={<ButtonLink href="/tickets/new">New ticket</ButtonLink>}
      />

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatTile
          label="Automation rate"
          value={formatPercent(runs.automation_rate)}
          hint={`${runs.succeeded} completed runs resolved without a human`}
        />
        <StatTile
          label="Escalation rate"
          value={formatPercent(runs.escalation_rate)}
          hint="Runs handed to the human queue"
        />
        <StatTile
          label="Guardrail overrides"
          value={formatPercent(runs.guardrail_override_rate)}
          hint="Model proposal changed by policy"
        />
        <StatTile
          label="Run latency"
          value={formatMs(runs.latency_p50_ms)}
          hint={`p95 ${formatMs(runs.latency_p95_ms)}`}
        />
        <StatTile
          label="Open SLA breaches"
          value={stats.open_sla_breached}
          emphasis={stats.open_sla_breached > 0}
          hint={<Link href="/tickets?sla_breached=true" className="hover:underline">View tickets →</Link>}
        />
        <StatTile
          label="Awaiting a human"
          value={stats.pending_handoffs}
          hint={<Link href="/handoffs" className="hover:underline">Open queue →</Link>}
        />
        <StatTile
          label="Runs"
          value={runs.total}
          hint={`${runs.in_flight} in flight · ${runs.failed} failed`}
        />
        <StatTile label="LLM spend" value={formatUsd(runs.total_cost_usd)} hint="All runs to date" />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card title="Tickets by status">
          <ul className="space-y-2.5">
            {TICKET_STATUSES.map((status) => {
              const count = stats.tickets_by_status[status];
              const share = totalTickets ? (count / totalTickets) * 100 : 0;
              return (
                <li key={status}>
                  <Link
                    href={`/tickets?status=${status}`}
                    className="flex justify-between text-sm hover:underline"
                  >
                    <span>{humanize(status)}</span>
                    <span className="tabular-nums text-slate-600">{count}</span>
                  </Link>
                  <div className="mt-1 h-1.5 rounded bg-slate-100">
                    <div className="h-1.5 rounded bg-slate-700" style={{ width: `${share}%` }} />
                  </div>
                </li>
              );
            })}
          </ul>
        </Card>

        <Card title="Most frequent guardrails" className="lg:col-span-2">
          {guardrails.length === 0 ? (
            <EmptyState>No guardrail has overridden the model yet.</EmptyState>
          ) : (
            <ul className="divide-y divide-slate-100">
              {guardrails.map(([rule, count]) => (
                <li key={rule} className="flex items-center justify-between py-2 text-sm">
                  <Badge tone="accent">{rule}</Badge>
                  <span className="tabular-nums text-slate-600">{count}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <Card
        title="Recent tickets"
        actions={<Link href="/tickets" className="text-xs font-medium text-slate-600 hover:underline">All tickets →</Link>}
        className="mt-6"
      >
        <TicketTable tickets={recent.items} />
      </Card>
    </>
  );
}
