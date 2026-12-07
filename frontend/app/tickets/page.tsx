import type { Metadata } from "next";

import { TicketFilters } from "../components/tickets/TicketFilters";
import { TicketList } from "../components/tickets/TicketList";
import { ButtonLink } from "../components/ui/Button";
import { Card, PageHeader } from "../components/ui/Card";
import { serverApi } from "../lib/server-api";

export const metadata: Metadata = { title: "Tickets" };

const FILTER_KEYS = ["status", "priority", "category", "q", "sla_breached", "assignee"] as const;

export default async function TicketsPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const raw = await searchParams;
  const query = new URLSearchParams();
  for (const key of FILTER_KEYS) {
    const value = raw[key];
    for (const v of Array.isArray(value) ? value : value ? [value] : []) query.append(key, v);
  }
  query.set("limit", "25");
  const page = await serverApi.tickets(query);
  const queryString = query.toString();

  return (
    <>
      <PageHeader
        title="Tickets"
        subtitle="Newest first. Filters are saved in the URL."
        actions={<ButtonLink href="/tickets/new">New ticket</ButtonLink>}
      />
      <Card>
        <div className="mb-4">
          <TicketFilters />
        </div>
        <TicketList key={queryString} initial={page} query={queryString} />
      </Card>
    </>
  );
}
