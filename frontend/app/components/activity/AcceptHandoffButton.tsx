"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { api } from "../../lib/api";
import { ApiError, describeError } from "../../lib/errors";
import { Button } from "../ui/Button";

export function AcceptHandoffButton({ handoffId }: { handoffId: number }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function accept() {
    setBusy(true);
    setError(null);
    try {
      await api.acceptHandoff(handoffId);
      router.refresh();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        // Someone else took it between page load and click.
        setError(`Already accepted by ${String(err.problem.accepted_by ?? "another agent")}`);
        router.refresh();
      } else {
        setError(describeError(err));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col items-end gap-1">
      <Button onClick={accept} disabled={busy}>
        {busy ? "Accepting…" : "Accept"}
      </Button>
      {error && (
        <p role="alert" className="text-xs text-rose-600">
          {error}
        </p>
      )}
    </div>
  );
}
