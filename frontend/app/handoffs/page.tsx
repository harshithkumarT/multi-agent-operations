import type { Metadata } from "next";

import { HandoffList } from "../components/activity/HandoffList";
import { Card, PageHeader } from "../components/ui/Card";
import { serverApi } from "../lib/server-api";

export const metadata: Metadata = { title: "Escalation queue" };

export default async function HandoffsPage() {
  const handoffs = await serverApi.handoffQueue();
  return (
    <>
      <PageHeader
        title="Escalation queue"
        subtitle="Tickets the agent pipeline handed to a human, oldest first. Accepting assigns the ticket to you."
      />
      <Card>
        <HandoffList handoffs={handoffs} showTicket />
      </Card>
    </>
  );
}
