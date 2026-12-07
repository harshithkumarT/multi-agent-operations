# ADR 0001: Agent runs are asynchronous jobs, not request handlers

- Status: accepted
- Date: 2026-12-06

## Context

In v1, `POST /tickets/{id}/run-agent` called the router model, then a
specialist model, inside the HTTP request. That design had four problems:

1. **Latency.** Two sequential LLM calls take 2–20 s at p95. That holds a
   server worker and a client connection the whole time, and runs into proxy
   timeouts (Render, Vercel and most load balancers cut off at 30–100 s).
2. **No retries.** A provider 429 or timeout surfaced as a 500 to the operator,
   and the ticket stayed untouched with no record of the attempt.
3. **Duplicate work.** A double-click or client retry ran the pipeline twice
   and could apply two different outcomes to the same ticket.
4. **Coupled scaling.** LLM-bound work and API traffic scaled together.

## Decision

`POST /api/v1/tickets/{id}/runs` inserts an `agent_runs` row with status
`queued` and returns **202 Accepted** with a `Location` header. Workers
execute the run. Clients poll `GET /api/v1/runs/{id}`.

- **Idempotency.** An optional `Idempotency-Key` header is unique per ticket
  (DB constraint). Replays return the original run with 200.
- **One run in flight per ticket.** This is a partial unique index on
  `agent_runs(ticket_id) WHERE status IN ('queued','running')`. Because the
  database enforces it, it is race-free by construction.
- **No transaction held across model calls.** The worker claims the run in one
  short transaction, calls the model with no DB session open, and then
  finalises in a second transaction. Row locks last milliseconds, not seconds.
- **Human decisions win.** At finalisation the ticket is re-read under
  `FOR UPDATE`. If an operator moved it out of an agent-workable state while
  the model was thinking, the result is recorded (`applied: false` in the audit
  event) but not applied.
- **Fail safe.** A run that exhausts its retries, or fails permanently,
  escalates the ticket to the human queue with the error as the handoff
  reason. A ticket is never left silently stuck in `open`.

## Consequences

- The UI has to poll, or later subscribe. Polling at 1 s is acceptable at
  current volumes. An SSE endpoint driven by `LISTEN/NOTIFY` is the natural
  next step.
- Single-instance deployments can run the worker inside the API process
  (`WORKER_EMBEDDED=true`). This uses the same code path, but scaling and
  resource isolation are lost.
