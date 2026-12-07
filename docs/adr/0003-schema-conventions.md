# ADR 0003: Schema and data conventions

- Status: accepted
- Date: 2026-12-06

## Decisions

**Timestamps are `timestamptz`, always UTC, never naive.** v1 stored
`created_at` as free-form strings such as `"October 2, 2026"`, which cannot be
sorted, compared or used for SLA maths. The `UTCDateTime` column type rejects
naive datetimes at bind time. Ruff's `DTZ` rules reject `datetime.now()`
without a timezone in code.

**Enums are constrained `VARCHAR`, not native Postgres `ENUM`s.** Adding a value
to a native enum is `ALTER TYPE ... ADD VALUE`. Before PG 12 that could not run
in a transaction, and removing a value is not supported at all. A `CHECK`
constraint is an ordinary, reversible migration. Values are lowercase
snake_case, so they can be used as API identifiers.

**Optimistic concurrency on tickets.** `tickets.version` is SQLAlchemy's
`version_id_col`, and the API exposes it as a weak `ETag`. Clients send
`If-Match` on writes and get **412** when stale. A race between the check and
the write is caught at flush time and returned as **409**. Two operators can no
longer silently overwrite each other's change.

**Lifecycle in code, not ad hoc.** Status changes go through
`domain/state_machine.py`, whether they come from a human or the pipeline.
Illegal moves return 409 with the list of allowed targets, and the API exposes
`allowed_transitions` so the UI never offers an invalid action.

**Append-only audit log.** Every state change writes one `ticket_events` row,
with actor, type and JSON diff, in the *same transaction* as the change. The
log therefore cannot drift from reality.

**Deterministic constraint names** come from a SQLAlchemy naming convention,
so Alembic autogenerate produces stable diffs. CI runs `alembic check` to fail
the build when models and migrations disagree.

**No hard deletes for tickets.** Support records are evidence, so tickets are
closed, not deleted. v1's `DELETE /tickets/{id}` was removed.

**Keyset pagination** (`?cursor=<last id>`), not `OFFSET`. It is stable under
concurrent inserts, and its cost does not grow with page depth.
