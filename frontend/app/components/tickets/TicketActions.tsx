"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { api } from "../../lib/api";
import { describeError } from "../../lib/errors";
import { humanize } from "../../lib/format";
import type { Ticket, TicketStatus } from "../../types/api";
import { Button } from "../ui/Button";
import { ErrorNotice } from "../ui/Card";

const DESTRUCTIVE: ReadonlySet<TicketStatus> = new Set(["escalated", "closed"]);

/**
 * Status transitions and assignment. Only transitions the backend reports as
 * legal are offered, and every write carries the ticket version (If-Match) so
 * a concurrent edit is rejected instead of silently overwritten.
 */
export function TicketActions({ ticket }: { ticket: Ticket }) {
  const router = useRouter();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [assignee, setAssignee] = useState(ticket.assignee ?? "");

  async function run(label: string, action: () => Promise<unknown>) {
    setBusy(label);
    setError(null);
    try {
      await action();
      router.refresh();
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(null);
    }
  }

  const trimmed = assignee.trim();

  return (
    <div className="space-y-4">
      <ErrorNotice message={error} />

      <div>
        <p className="mb-2 text-xs font-medium uppercase tracking-wide text-slate-500">
          Move to
        </p>
        {ticket.allowed_transitions.length === 0 ? (
          <p className="text-sm text-slate-500">This ticket is closed.</p>
        ) : (
          <div className="flex flex-wrap gap-2">
            {ticket.allowed_transitions.map((status) => (
              <Button
                key={status}
                variant={DESTRUCTIVE.has(status) ? "danger" : "secondary"}
                disabled={busy !== null}
                onClick={() =>
                  run(status, () => api.updateTicket(ticket.id, ticket.version, { status }))
                }
              >
                {busy === status ? "Saving…" : humanize(status)}
              </Button>
            ))}
          </div>
        )}
      </div>

      <form
        className="flex items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          void run("assign", () => api.assignTicket(ticket.id, ticket.version, trimmed || null));
        }}
      >
        <label className="flex flex-1 flex-col gap-1 text-xs font-medium uppercase tracking-wide text-slate-500">
          Assignee
          <input
            value={assignee}
            onChange={(event) => setAssignee(event.target.value)}
            maxLength={100}
            placeholder="Unassigned"
            disabled={ticket.status === "closed"}
            className="rounded-md border border-slate-300 px-2.5 py-1.5 text-sm font-normal normal-case tracking-normal text-slate-900 focus:border-slate-500 focus:outline-none"
          />
        </label>
        <Button
          type="submit"
          variant="secondary"
          disabled={busy !== null || trimmed === (ticket.assignee ?? "") || ticket.status === "closed"}
        >
          {busy === "assign" ? "Saving…" : "Save"}
        </Button>
      </form>
    </div>
  );
}
