import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { RunSummary } from "../../components/runs/RunSummary";
import { StepWaterfall } from "../../components/runs/StepWaterfall";
import { Card, EmptyState, Field, PageHeader } from "../../components/ui/Card";
import { formatDateTime, formatUsd } from "../../lib/format";
import { serverApi } from "../../lib/server-api";

type Params = { params: Promise<{ id: string }> };

export const metadata: Metadata = { title: "Run trace" };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export default async function RunPage({ params }: Params) {
  const { id } = await params;
  // A malformed id is a bad link, not a server fault: 404 instead of a 422 → 500.
  if (!UUID.test(id)) notFound();
  const run = await serverApi.run(id);

  return (
    <>
      <PageHeader
        title="Run trace"
        subtitle={
          <>
            <span className="font-mono text-xs">{run.id}</span> ·{" "}
            <Link href={`/tickets/${run.ticket_id}`} className="hover:underline">
              Ticket #{run.ticket_id}
            </Link>
          </>
        }
      />

      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="Outcome" className="lg:col-span-2">
          <RunSummary run={run} />
        </Card>
        <Card title="Execution">
          <dl className="grid grid-cols-2 gap-4">
            <Field label="Requested by">{run.requested_by}</Field>
            <Field label="Attempts">
              {run.attempts} / {run.max_attempts}
            </Field>
            <Field label="Prompt tokens">{run.prompt_tokens.toLocaleString()}</Field>
            <Field label="Completion tokens">{run.completion_tokens.toLocaleString()}</Field>
            <Field label="Cost">{formatUsd(run.cost_usd)}</Field>
            <Field label="Queued">{formatDateTime(run.created_at)}</Field>
            <Field label="Started">{formatDateTime(run.started_at)}</Field>
            <Field label="Finished">{formatDateTime(run.finished_at)}</Field>
          </dl>
        </Card>
      </div>

      <Card title="Pipeline steps" className="mt-6">
        {run.steps.length === 0 ? (
          <EmptyState>No steps recorded yet — the run is {run.status}.</EmptyState>
        ) : (
          <StepWaterfall steps={run.steps} />
        )}
      </Card>
    </>
  );
}
