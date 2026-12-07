import Link from "next/link";

import type { Run } from "../../types/api";
import { formatDateTime, formatMs } from "../../lib/format";
import { ActionBadge, RunStatusBadge } from "../ui/Badge";
import { EmptyState } from "../ui/Card";

export function RunHistory({ runs }: { runs: Run[] }) {
  if (runs.length === 0) return <EmptyState>The agent has not run on this ticket.</EmptyState>;
  return (
    <ul className="divide-y divide-slate-100">
      {runs.map((run) => (
        <li key={run.id}>
          <Link
            href={`/runs/${run.id}`}
            className="flex flex-wrap items-center gap-3 py-2 text-sm hover:bg-slate-50"
          >
            <RunStatusBadge status={run.status} />
            <ActionBadge action={run.final_action} />
            <span className="text-slate-600">{formatMs(run.latency_ms)}</span>
            <span className="text-slate-500">by {run.requested_by}</span>
            <span className="ml-auto text-xs text-slate-500">{formatDateTime(run.created_at)}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
