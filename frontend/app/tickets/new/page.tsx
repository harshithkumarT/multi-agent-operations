import type { Metadata } from "next";

import { CreateTicketForm } from "../../components/tickets/CreateTicketForm";
import { Card, PageHeader } from "../../components/ui/Card";

export const metadata: Metadata = { title: "New ticket" };

export default function NewTicketPage() {
  return (
    <>
      <PageHeader
        title="New ticket"
        subtitle="The SLA clock starts when the ticket is created; its target depends on priority."
      />
      <Card className="max-w-3xl">
        <CreateTicketForm />
      </Card>
    </>
  );
}
