# Architecture

## Components

```mermaid
flowchart LR
    subgraph Browser
        UI[Next.js ops console]
    end
    subgraph Vercel
        BFF["/api/backend/* route handler<br/>(adds API key server-side)"]
    end
    subgraph Backend
        API[FastAPI API<br/>auth · rate limit · problem+json]
        W1[Worker]
        W2[Worker]
    end
    DB[(Postgres<br/>tickets · agent_runs · run_steps<br/>handoffs · ticket_events)]
    LLM[[LLM provider<br/>structured outputs]]

    UI --> BFF --> API
    API -- "INSERT run (queued)" --> DB
    W1 & W2 -- "claim: FOR UPDATE SKIP LOCKED" --> DB
    W1 & W2 -- "redacted ticket" --> LLM
    API -. /metrics .-> Prom[(Prometheus)]
    W1 -. /metrics .-> Prom
```

The browser never holds a credential. The Next.js server-side proxy attaches
the API key and forwards only `api/v1/*` paths.

## Code layout (backend)

```
app/
├── api/          HTTP only: routing, headers (ETag, Location), status codes
├── services/     Use cases. One function = one transaction = one audit event
├── domain/       Pure rules: lifecycle state machine, SLA targets, enums
├── agents/       Pipeline: safety -> router -> specialist -> guardrails
│                 LLM client interface (OpenAI + deterministic fake), prompts
├── models/       SQLAlchemy tables
├── schemas/      Public API contract (pydantic), separate from tables
├── core/         Config, logging, errors, auth, rate limiting, metrics, middleware
└── worker.py     Claims and executes runs; standalone or embedded
```

Dependencies point inward: `api -> services -> domain/agents/models`. Nothing
in `domain/` or `agents/` imports FastAPI or touches the database. The
pipeline gets an immutable `TicketSnapshot` and returns a `PipelineResult`,
which is why it can be unit-tested and evaluated offline.

## Run lifecycle

```mermaid
sequenceDiagram
    autonumber
    participant Op as Operator
    participant API
    participant DB as Postgres
    participant W as Worker
    participant M as Model

    Op->>API: POST /tickets/42/runs (Idempotency-Key)
    API->>DB: INSERT agent_runs(queued) + ticket_event (1 txn)
    API-->>Op: 202 Accepted, Location: /runs/{id}
    W->>DB: claim (SKIP LOCKED), lease 120 s
    Note over W: no DB transaction open from here
    W->>W: redact PII, screen injection
    W->>M: route (RoutingDecision)
    W->>M: specialist (SpecialistDecision)
    W->>W: guardrails -> final action
    W->>DB: finalise: fence on worker_id, lock ticket,<br/>apply transition, handoff, steps, events (1 txn)
    Op->>API: GET /runs/{id} (poll)
    API-->>Op: succeeded + full trace
```

Run states: `queued -> running -> succeeded | failed`, with transient failures
going back to `queued`.

| Failure | Behaviour |
|---|---|
| Model timeout, 429 or 5xx | Retried with exponential backoff and jitter, up to `RUN_MAX_ATTEMPTS` |
| Schema violation, refusal or bug | Fails immediately: ticket escalated, handoff opened with the error |
| Worker crash | The lease expires and another worker reclaims the run |
| Stale worker returns late | Fenced out and its result discarded |
| Operator changes the ticket mid-run | Result recorded, not applied (`applied: false`) |
| Duplicate request | The same `Idempotency-Key` returns the original run |
| Concurrent request for the same ticket | 409, enforced by a partial unique index |

## Data model

```mermaid
erDiagram
    tickets ||--o{ agent_runs : has
    tickets ||--o{ handoffs : has
    tickets ||--o{ ticket_events : "audit log"
    agent_runs ||--o{ run_steps : trace
    agent_runs |o--o{ handoffs : caused

    tickets {
        int id PK
        varchar status "CHECK: open|pending_customer|escalated|resolved|closed"
        varchar priority
        timestamptz sla_due_at
        int version "optimistic lock"
    }
    agent_runs {
        uuid id PK
        varchar status "queued|running|succeeded|failed"
        varchar idempotency_key "unique per ticket"
        timestamptz available_at "backoff"
        timestamptz lease_expires_at
        varchar proposed_action
        varchar final_action
        jsonb guardrails_triggered
        numeric cost_usd
    }
```

## Ticket lifecycle

```mermaid
stateDiagram-v2
    [*] --> open
    open --> pending_customer
    open --> escalated
    open --> resolved
    pending_customer --> open
    pending_customer --> escalated
    pending_customer --> resolved
    escalated --> open
    escalated --> pending_customer
    escalated --> resolved
    resolved --> open : reopen
    resolved --> closed
    closed --> [*]
```

The agent only works `open` and `pending_customer` tickets. An escalated ticket
belongs to a human until a human hands it back.

## Observability

- **Logs:** JSON lines with `request_id` (taken from `X-Request-ID` or
  generated, and echoed back) and `run_id`. One API request and the worker run
  it caused can be joined in any log store.
- **Metrics** (`/metrics`): request rate and latency by *route template*, run
  outcomes by route, run and per-step latency histograms, guardrail triggers
  by rule, LLM tokens by model, and queue depth.
- **Traces:** every run stores each step with timing, input, output, error and
  tokens, viewable in the UI.
- **Health:** `/health/live` touches no dependencies; `/health/ready` checks
  the database. A database outage therefore takes instances out of rotation
  without the orchestrator killing them.

## Scaling path

| Pressure | Next step |
|---|---|
| More API traffic | Stateless API: add replicas. Move rate limiting to Redis ([ADR 0004](adr/0004-rate-limiting.md)) |
| More runs | Add workers (they coordinate only through `SKIP LOCKED`) |
| Idle polling load | `LISTEN/NOTIFY` wake-ups, then a broker behind `claim_next` ([ADR 0002](adr/0002-postgres-job-queue.md)) |
| UI polling | Server-sent events for run status |
| Event history growth | Partition `ticket_events` and `run_steps` by month |
| Model cost | Route easy tickets to a smaller model; cache router decisions by content hash |
