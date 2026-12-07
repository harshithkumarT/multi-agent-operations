import type {
  Handoff,
  Run,
  RunDetail,
  Ticket,
  TicketCreate,
  TicketPage,
  TicketUpdate,
} from "../types/api";
import { toApiError } from "./errors";

// Browser-side client. Requests go through the same-origin proxy at
// /api/backend, which attaches the API key on the server.
const BASE = "/api/backend/api/v1";

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body) headers.set("Content-Type", "application/json");
  headers.set("Accept", "application/json");

  const response = await fetch(`${BASE}${path}`, { ...init, headers, cache: "no-store" });
  if (!response.ok) throw await toApiError(response);
  return (await response.json()) as T;
}

const ifMatch = (version: number) => ({ "If-Match": `W/"${version}"` });

export const api = {
  listTickets: (query: URLSearchParams) =>
    request<TicketPage>(`/tickets?${query.toString()}`),

  createTicket: (body: TicketCreate) =>
    request<Ticket>("/tickets", { method: "POST", body: JSON.stringify(body) }),

  updateTicket: (id: number, version: number, body: TicketUpdate) =>
    request<Ticket>(`/tickets/${id}`, {
      method: "PATCH",
      headers: ifMatch(version),
      body: JSON.stringify(body),
    }),

  assignTicket: (id: number, version: number, assignee: string | null) =>
    request<Ticket>(`/tickets/${id}/assignment`, {
      method: "PUT",
      headers: ifMatch(version),
      body: JSON.stringify({ assignee }),
    }),

  /** Queue an agent run. The idempotency key makes retries (double clicks,
   *  flaky networks) return the same run instead of starting another. */
  requestRun: (ticketId: number, idempotencyKey: string) =>
    request<Run>(`/tickets/${ticketId}/runs`, {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
    }),

  getRun: (id: string) => request<RunDetail>(`/runs/${encodeURIComponent(id)}`),

  acceptHandoff: (id: number) =>
    request<Handoff>(`/handoffs/${id}/accept`, { method: "POST" }),
};
