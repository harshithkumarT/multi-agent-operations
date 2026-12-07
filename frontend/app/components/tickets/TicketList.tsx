"use client";

import { useState } from "react";

import { api } from "../../lib/api";
import { describeError } from "../../lib/errors";
import type { TicketPage } from "../../types/api";
import { Button } from "../ui/Button";
import { ErrorNotice } from "../ui/Card";
import { TicketTable } from "./TicketTable";

/**
 * First page is server-rendered; "Load more" follows the keyset cursor from
 * the browser. The parent keys this component by the filter query, so changing
 * filters starts a fresh list instead of appending to a stale one.
 */
export function TicketList({ initial, query }: { initial: TicketPage; query: string }) {
  const [items, setItems] = useState(initial.items);
  const [cursor, setCursor] = useState(initial.next_cursor);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function loadMore() {
    if (!cursor) return;
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams(query);
      params.set("cursor", cursor);
      const page = await api.listTickets(params);
      setItems((current) => [...current, ...page.items]);
      setCursor(page.next_cursor);
    } catch (err) {
      setError(describeError(err));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-4">
      <TicketTable tickets={items} />
      <ErrorNotice message={error} />
      {cursor && (
        <div className="flex justify-center">
          <Button variant="secondary" onClick={loadMore} disabled={loading}>
            {loading ? "Loading…" : "Load more"}
          </Button>
        </div>
      )}
    </div>
  );
}
