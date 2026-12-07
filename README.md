# Multi-Agent Operations

A customer-support operations platform where an LLM agent pipeline triages and
resolves tickets. The model never acts directly: it **proposes** an action, a
deterministic policy layer **decides** it, and anything the model shouldn't
handle goes to a human queue with the reason attached.

[![CI](https://github.com/harshithkumarT/multi-agent-operations/actions/workflows/ci.yml/badge.svg)](https://github.com/harshithkumarT/multi-agent-operations/actions/workflows/ci.yml)

**Stack:** FastAPI · SQLAlchemy 2 · Postgres · Alembic · OpenAI structured outputs ·
Prometheus · Next.js 16 · Docker · GitHub Actions

```mermaid
flowchart LR
    T[Ticket] --> R[Redact PII<br/>screen injection]
    R --> RT[Router model]
    RT --> SP[Specialist model<br/>billing / order / support]
    SP --> G{Guardrails}
    G -- resolve / request_info --> C[Customer reply]
    G -- escalate --> H[Human handoff queue]
```

## What makes this production-shaped

| Problem | How it's handled | Where |
|---|---|---|
| LLM calls are slow and flaky | Runs are **async jobs**: `202 Accepted` + polling. Retries with backoff and jitter for transient errors only | [ADR 0001](docs/adr/0001-async-agent-runs.md) |
| Double-clicks and client retries | `Idempotency-Key` per ticket, plus a partial unique index allowing only **one run in flight per ticket** | `models/run.py` |
| Durable queue without extra infrastructure | Postgres `FOR UPDATE SKIP LOCKED`, leases, and **fencing** so a worker that lost its lease can't write results | [ADR 0002](docs/adr/0002-postgres-job-queue.md) |
| Model output is untrusted | Strict JSON-schema outputs. Ordered, **monotonic** guardrails that can only make the outcome more conservative, and every rule that fires is recorded | [ADR 0005](docs/adr/0005-model-proposes-policy-decides.md) |
| PII and prompt injection | Emails, phones and Luhn-valid cards are redacted before any model call. Ticket text is passed as delimited data. Injection attempts escalate deterministically | `agents/safety.py` |
| Lost updates between operators | `ETag` / `If-Match` optimistic locking → 412; races caught at flush → 409 | [ADR 0003](docs/adr/0003-schema-conventions.md) |
| Invalid status changes | Explicit lifecycle state machine shared by humans and agents. The API returns `allowed_transitions` | `domain/state_machine.py` |
| "Who changed this?" | Append-only audit log written in the same transaction as each change | `ticket_events` |
| Automation failure | **Fail safe**: a run that can't finish escalates the ticket to a human and never leaves it stuck | `services/runs.py` |
| Is the new prompt better? | Offline **eval harness** with a labelled set, confusion matrix and an **unsafe auto-resolve** gate | `backend/evals/` |
| Operating it | JSON logs with request and run correlation IDs, Prometheus metrics, liveness vs readiness probes, per-step traces with token cost | [architecture](docs/architecture.md#observability) |
| Credentials in the browser | The Next.js server-side proxy adds the API key. The browser never sees it. Role-based access: viewer < operator < supervisor | `frontend/app/api/backend` |

## Quick start

```bash
# Full stack: Postgres, migrations, API, 2 workers
docker compose up --build              # API on :8000, docs at /docs

# or locally without Docker (SQLite + embedded worker, no API key needed for the model)
cd backend
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
cp .env.example .env
.venv/bin/alembic upgrade head && .venv/bin/python -m scripts.seed
.venv/bin/uvicorn app.main:app --reload

cd ../frontend && cp .env.example .env.local && npm ci && npm run dev   # :3000
```

`LLM_PROVIDER=fake` (the default locally) uses a deterministic offline model,
so everything runs without an OpenAI key. Set `LLM_PROVIDER=openai` and
`OPENAI_API_KEY` for the real thing.

```bash
curl -s -X POST localhost:8000/api/v1/tickets -H 'X-API-Key: dev-operator-key' \
  -H 'Content-Type: application/json' \
  -d '{"subject":"Charged twice","message":"My card was charged twice","category":"billing"}'

curl -s -X POST localhost:8000/api/v1/tickets/1/runs -H 'X-API-Key: dev-operator-key' \
  -H 'Idempotency-Key: 6f1c…'     # -> 202, Location: /api/v1/runs/{id}
```

## API

| Method | Path | Notes |
|---|---|---|
| `GET` | `/api/v1/tickets` | Filters: `status`, `priority`, `category`, `assignee`, `q`, `sla_breached`. Keyset pagination with `cursor` |
| `POST` | `/api/v1/tickets` | 201 + `Location` + `ETag` |
| `GET` / `PATCH` | `/api/v1/tickets/{id}` | `PATCH` honours `If-Match`; status changes validated against the lifecycle |
| `PUT` | `/api/v1/tickets/{id}/assignment` | |
| `POST` | `/api/v1/tickets/{id}/runs` | 202 queued; 200 on idempotent replay; 409 if a run is in flight or the ticket is human-owned |
| `GET` | `/api/v1/runs/{id}` | Outcome, guardrails fired, tokens, cost and step-by-step trace |
| `GET` | `/api/v1/tickets/{id}/events` · `/handoffs` · `/runs` | Audit log, escalations, run history |
| `GET` / `POST` | `/api/v1/handoffs` · `/handoffs/{id}/accept` | Human escalation queue; accepting is race-safe |
| `GET` | `/api/v1/stats` | Automation rate, escalation rate, guardrail override rate, p50/p95, cost |
| `GET` | `/health/live` · `/health/ready` · `/metrics` | |

Every error is [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457) `application/problem+json` with a stable `code` and the `request_id`.

## Quality gates

```bash
make check     # ruff, mypy --strict, pytest (coverage ≥ 85%), evals
```

- **100+ tests.** They cover unit tests for policy, safety, the state machine
  and the token bucket, and integration tests for idempotency, the
  one-run-per-ticket invariant, retry then success, bounded retries, the
  permanent-failure escalation, lease-loss fencing, human-wins-mid-run,
  optimistic locking, RBAC, rate limiting and a migration/model drift check.
  They run on SQLite locally and **on Postgres 17 in CI**.
- **Evals.** `python -m evals.run_evals` scores routing accuracy, action
  accuracy, a confusion matrix, per-tag breakdowns and unsafe auto-resolves.
  CI runs it against the deterministic fake to keep the harness honest. Run it
  with `LLM_PROVIDER=openai` before changing a prompt or model. The fake's
  scores say nothing about model quality, because the dataset and the fake's
  heuristics were written together.

## Repository layout

```
backend/
  app/{api,services,domain,agents,models,schemas,core}   see docs/architecture.md
  migrations/      Alembic (CI checks the models and migrations match)
  evals/           labelled dataset + eval runner
  tests/{unit,integration}
frontend/          Next.js ops console (dashboard, queue, ticket, run trace, handoffs)
docs/              architecture + ADRs
```

## Design docs

- [Architecture](docs/architecture.md): components, run lifecycle, failure modes, data model, scaling path
- ADRs: [async runs](docs/adr/0001-async-agent-runs.md) ·
  [Postgres job queue](docs/adr/0002-postgres-job-queue.md) ·
  [schema conventions](docs/adr/0003-schema-conventions.md) ·
  [rate limiting](docs/adr/0004-rate-limiting.md) ·
  [model proposes, policy decides](docs/adr/0005-model-proposes-policy-decides.md)

## Known limits and next steps

- The rate limiter is per process. Multi-replica deployments need the Redis
  store ([ADR 0004](docs/adr/0004-rate-limiting.md)).
- Run status is polled. Server-sent events driven by Postgres `LISTEN/NOTIFY`
  would remove the polling.
- Self-reported model confidence is a weak signal. Calibrate it against
  labelled production data.
- API keys suit service-to-service calls. Human operators should sign in
  through OIDC/SSO.

## Author

**Harshithkumar T**: Full-stack software engineer
