import Link from "next/link";

import type { Run } from "../../types/api";
import { formatMs, formatPercent, formatUsd, humanize } from "../../lib/format";
import { ActionBadge, Badge, RunStatusBadge } from "../ui/Badge";
import { Field } from "../ui/Card";

/** Outcome of one agent run: what the model proposed and what policy decided. */
export function RunSummary({ run }: { run: Run }) {
  const overridden =
    run.proposed_action !== null && run.proposed_action !== run.final_action;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <RunStatusBadge status={run.status} />
        {overridden && <Badge tone="accent">Overridden by guardrails</Badge>}
        <Link href={`/runs/${run.id}`} className="ml-auto text-xs font-medium text-slate-600 hover:underline">
          View trace →
        </Link>
      </div>

      <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <Field label="Route">
          {run.route ? humanize(run.route) : "—"}{" "}
          <span className="text-slate-500">({formatPercent(run.route_confidence)})</span>
        </Field>
        <Field label="Proposed"><ActionBadge action={run.proposed_action} /></Field>
        <Field label="Final"><ActionBadge action={run.final_action} /></Field>
        <Field label="Latency / cost">
          {formatMs(run.latency_ms)} · {formatUsd(run.cost_usd)}
        </Field>
      </dl>

      {run.guardrails_triggered.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-medium uppercase tracking-wide text-slate-500">Guardrails</span>
          {run.guardrails_triggered.map((rule) => (
            <Badge key={rule} tone="accent">{rule}</Badge>
          ))}
        </div>
      )}

      {run.customer_reply && (
        <div>
          <p className="text-xs font-medium uppercase tracking-wide text-slate-500">Customer reply</p>
          <p className="mt-1 whitespace-pre-wrap rounded-md bg-slate-50 p-3 text-sm text-slate-800">
            {run.customer_reply}
          </p>
        </div>
      )}
      {run.internal_note && (
        <div>
          <p className="text-xs font-medium uppercase tracking-wide text-slate-500">Internal note</p>
          <p className="mt-1 text-sm text-slate-700">{run.internal_note}</p>
        </div>
      )}
      {run.error && (
        <p className="rounded-md bg-rose-50 p-3 font-mono text-xs text-rose-700">{run.error}</p>
      )}
    </div>
  );
}
