import "server-only";

import { notFound } from "next/navigation";
import { connection } from "next/server";

import type {
  Handoff,
  RunDetail,
  Run,
  Stats,
  Ticket,
  TicketEvent,
  TicketPage,
} from "../types/api";
import { toApiError } from "./errors";

// Server Components read the backend directly. The API key lives only in the
// server environment and is never sent to the browser.
function backendConfig(): { baseUrl: string; apiKey: string } {
  const baseUrl = process.env.BACKEND_URL;
  const apiKey = process.env.BACKEND_API_KEY;
  if (!baseUrl || !apiKey) {
    throw new Error("BACKEND_URL and BACKEND_API_KEY must be set");
  }
  return { baseUrl: baseUrl.replace(/\/$/, ""), apiKey };
}

async function get<T>(path: string): Promise<T> {
  // Live operational data: never fetch at build time, always per request.
  await connection();
  const { baseUrl, apiKey } = backendConfig();
  const response = await fetch(`${baseUrl}${path}`, {
    headers: { "X-API-Key": apiKey, Accept: "application/json" },
    // Operational data must always be fresh.
    cache: "no-store",
  });
  if (response.status === 404) notFound();
  if (!response.ok) throw await toApiError(response);
  return (await response.json()) as T;
}

export const serverApi = {
  stats: () => get<Stats>("/api/v1/stats"),
  tickets: (query: URLSearchParams) =>
    get<TicketPage>(`/api/v1/tickets?${query.toString()}`),
  ticket: (id: number) => get<Ticket>(`/api/v1/tickets/${id}`),
  ticketRuns: (id: number) => get<Run[]>(`/api/v1/tickets/${id}/runs`),
  ticketEvents: (id: number) => get<TicketEvent[]>(`/api/v1/tickets/${id}/events`),
  ticketHandoffs: (id: number) => get<Handoff[]>(`/api/v1/tickets/${id}/handoffs`),
  run: (id: string) => get<RunDetail>(`/api/v1/runs/${encodeURIComponent(id)}`),
  handoffQueue: () => get<Handoff[]>("/api/v1/handoffs?status=pending"),
};
