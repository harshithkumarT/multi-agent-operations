"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { api } from "../../lib/api";
import { describeError } from "../../lib/errors";
import type { RunStatus } from "../../types/api";
import { Button } from "../ui/Button";
import { ErrorNotice } from "../ui/Card";

const POLL_INTERVAL_MS = 1_000;
const POLL_TIMEOUT_MS = 120_000;
const TERMINAL: ReadonlySet<RunStatus> = new Set(["succeeded", "failed"]);

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/**
 * Queues an agent run and follows it to completion. Runs are asynchronous on
 * the backend (a worker picks them up), so the button polls the run resource
 * and refreshes the page once the outcome is known.
 */
export function RunAgentButton({ ticketId, disabled }: { ticketId: number; disabled: boolean }) {
  const router = useRouter();
  const [status, setStatus] = useState<RunStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const cancelled = useRef(false);

  useEffect(() => {
    cancelled.current = false;
    return () => {
      cancelled.current = true;
    };
  }, []);

  async function start() {
    setError(null);
    setStatus("queued");
    try {
      // A fresh key per click: a retried request for the same click (network
      // blip) reuses the run instead of queueing a duplicate.
      const run = await api.requestRun(ticketId, crypto.randomUUID());
      const deadline = Date.now() + POLL_TIMEOUT_MS;
      let current = run.status;
      while (!TERMINAL.has(current) && !cancelled.current) {
        if (Date.now() > deadline) {
          throw new Error("The run is taking longer than expected. Check back shortly.");
        }
        await sleep(POLL_INTERVAL_MS);
        current = (await api.getRun(run.id)).status;
        setStatus(current);
      }
      if (!cancelled.current) router.refresh();
    } catch (err) {
      setError(describeError(err));
    } finally {
      setStatus(null);
    }
  }

  const label =
    status === "queued" ? "Queued…" : status === "running" ? "Agent working…" : "Run agent";

  return (
    <div className="flex flex-col items-end gap-2">
      <Button onClick={start} disabled={disabled || status !== null} aria-live="polite">
        {label}
      </Button>
      <ErrorNotice message={error} />
    </div>
  );
}
