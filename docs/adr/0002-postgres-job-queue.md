# ADR 0002: Postgres as the job queue (`FOR UPDATE SKIP LOCKED`)

- Status: accepted
- Date: 2026-12-06

## Context

Async runs ([ADR 0001](0001-async-agent-runs.md)) need a durable queue. The
candidates were Celery with Redis or RabbitMQ, a managed queue (SQS or Cloud
Tasks), or the Postgres database the app already uses.

## Decision

The `agent_runs` table *is* the queue. Each worker loops over this query:

```sql
SELECT ... FROM agent_runs
WHERE (status = 'queued'  AND available_at     <= now())
   OR (status = 'running' AND lease_expires_at <  now())   -- crashed worker
ORDER BY available_at
LIMIT 1
FOR UPDATE SKIP LOCKED;
```

and in the same transaction sets `status='running'`, `attempts += 1`,
`worker_id` and `lease_expires_at`.

| Concern | How it is handled |
|---|---|
| Two workers taking the same job | `SKIP LOCKED`: the row is invisible to other claimers until commit |
| Worker crashes mid-run | The lease expires and another worker reclaims the run |
| Slow worker returns after losing its lease | **Fencing**: finalise checks `status='running' AND worker_id = me` under `FOR UPDATE`, otherwise the result is discarded |
| Transient model errors (timeouts, 429s, 5xx) | Re-queued with exponential backoff and full jitter (`available_at`) |
| Poison jobs | `max_attempts` limit, then `failed` and the ticket is escalated to a human |
| Enqueue is atomic with business writes | Same database, same transaction as the audit event |

The last row is the main reason for this choice. With an external broker,
"insert the audit event and enqueue the job" becomes a dual write that needs a
transactional outbox to be correct. Here it is one `COMMIT`.

The semantics are **at-least-once**. The pipeline itself makes only model
calls and has no external side effects. Every state change happens in the
fenced finalise transaction, so a duplicate execution costs tokens, never
correctness.

## Consequences

- No extra infrastructure to run, monitor or secure.
- Polling adds load: one indexed query per worker per idle second, served by
  `ix_agent_runs_status_available_at`. That is negligible below roughly a few
  hundred jobs per second. Past that, add `LISTEN/NOTIFY` wake-ups, or move to
  a broker *behind the same interface* (`claim_next` / `execute`).
- Tests run against SQLite, which ignores `SKIP LOCKED`. CI also runs the full
  suite against Postgres 17, so the locking behaviour is checked on the
  production engine.
