import Link from "next/link";

import type { Handoff } from "../../types/api";
import { formatDateTime } from "../../lib/format";
import { Badge } from "../ui/Badge";
import { EmptyState } from "../ui/Card";
import { AcceptHandoffButton } from "./AcceptHandoffButton";

export function HandoffList({
  handoffs,
  showTicket = false,
}: {
  handoffs: Handoff[];
  showTicket?: boolean;
}) {
  if (handoffs.length === 0) return <EmptyState>No escalations.</EmptyState>;
  return (
    <ul className="divide-y divide-slate-100">
      {handoffs.map((handoff) => (
        <li key={handoff.id} className="flex flex-wrap items-start gap-4 py-3">
          <div className="min-w-0 flex-1 space-y-1">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              {showTicket && (
                <Link href={`/tickets/${handoff.ticket_id}`} className="font-medium hover:underline">
                  Ticket #{handoff.ticket_id}
                </Link>
              )}
              <Badge tone={handoff.status === "pending" ? "warning" : "success"}>
                {handoff.status === "pending" ? "Awaiting a human" : `Accepted by ${handoff.accepted_by}`}
              </Badge>
            </div>
            <p className="text-sm text-slate-700">{handoff.reason}</p>
            <p className="text-xs text-slate-500">
              From {handoff.from_actor} · {formatDateTime(handoff.created_at)}
            </p>
          </div>
          {handoff.status === "pending" && <AcceptHandoffButton handoffId={handoff.id} />}
        </li>
      ))}
    </ul>
  );
}
