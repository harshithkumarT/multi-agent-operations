import Link from "next/link";

import type { Ticket } from "../../types/api";
import { formatDateTime, humanize } from "../../lib/format";
import { PriorityBadge, SlaBadge, StatusBadge } from "../ui/Badge";
import { EmptyState } from "../ui/Card";

export function TicketTable({ tickets }: { tickets: Ticket[] }) {
  if (tickets.length === 0) {
    return <EmptyState>No tickets match these filters.</EmptyState>;
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
          <tr>
            <th scope="col" className="py-2 pr-4 font-medium">Ticket</th>
            <th scope="col" className="py-2 pr-4 font-medium">Status</th>
            <th scope="col" className="py-2 pr-4 font-medium">Priority</th>
            <th scope="col" className="py-2 pr-4 font-medium">Category</th>
            <th scope="col" className="py-2 pr-4 font-medium">Assignee</th>
            <th scope="col" className="py-2 font-medium">SLA due</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {tickets.map((ticket) => (
            <tr key={ticket.id} className="align-top hover:bg-slate-50">
              <td className="py-2.5 pr-4">
                <Link href={`/tickets/${ticket.id}`} className="font-medium text-slate-900 hover:underline">
                  {ticket.subject}
                </Link>
                <div className="text-xs text-slate-500">#{ticket.id}</div>
              </td>
              <td className="py-2.5 pr-4"><StatusBadge status={ticket.status} /></td>
              <td className="py-2.5 pr-4"><PriorityBadge priority={ticket.priority} /></td>
              <td className="py-2.5 pr-4 text-slate-700">{humanize(ticket.category)}</td>
              <td className="py-2.5 pr-4 text-slate-700">{ticket.assignee ?? "—"}</td>
              <td className="py-2.5">
                <div className="flex flex-col items-start gap-1">
                  <span className="text-slate-700">{formatDateTime(ticket.sla_due_at)}</span>
                  <SlaBadge breached={ticket.sla_breached} />
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
