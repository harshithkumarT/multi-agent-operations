import type { TicketEvent } from "../../types/api";
import { formatDateTime, humanize } from "../../lib/format";
import { EmptyState } from "../ui/Card";

function summarise(event: TicketEvent): string | null {
  const d = event.data;
  switch (event.type) {
    case "ticket.status_changed":
      return `${humanize(String(d.from))} → ${humanize(String(d.to))}`;
    case "ticket.assigned":
      return `${d.from ?? "Unassigned"} → ${d.to ?? "Unassigned"}`;
    case "ticket.updated":
      return Object.keys(d).map(humanize).join(", ");
    case "run.completed":
      return `${humanize(String(d.proposed))} proposed, ${humanize(String(d.final))} applied${
        d.applied === false ? " (superseded by a human change)" : ""
      }`;
    case "run.failed":
      return `after ${d.attempts} attempt(s): ${d.error}`;
    default:
      return null;
  }
}

/** Append-only audit trail: who changed what, and when. */
export function EventTimeline({ events }: { events: TicketEvent[] }) {
  if (events.length === 0) return <EmptyState>No activity yet.</EmptyState>;
  return (
    <ol className="relative space-y-4 border-l border-slate-200 pl-5">
      {events.map((event) => {
        const detail = summarise(event);
        return (
          <li key={event.id} className="relative">
            <span className="absolute -left-[25px] top-1.5 h-2 w-2 rounded-full bg-slate-400 ring-4 ring-white" />
            <p className="text-sm text-slate-900">
              <span className="font-medium">{humanize(event.type)}</span>
              {detail && <span className="text-slate-600"> — {detail}</span>}
            </p>
            {event.note && <p className="text-sm italic text-slate-600">“{event.note}”</p>}
            <p className="text-xs text-slate-500">
              {event.actor} · {formatDateTime(event.created_at)}
            </p>
          </li>
        );
      })}
    </ol>
  );
}
