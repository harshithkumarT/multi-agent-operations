# ADR 0004: Rate limiting

- Status: accepted (with a known scaling limit)
- Date: 2026-12-06

## Context

v1 used a fixed-window counter in a module-level dict. It allowed 2× bursts at
window edges, its memory grew without bound (one entry per IP ever seen), it
was not thread-safe, and it returned 429 without `Retry-After`.

## Decision

- **Token bucket** per *validated* principal, or per client IP when the key is
  missing or invalid. Refill rate and burst are configurable
  (`RATE_LIMIT_PER_MINUTE`, `RATE_LIMIT_BURST`). Keying on the raw header was
  rejected in review: every made-up key would get a fresh bucket, disabling
  the limiter for key-guessing traffic, which is exactly the traffic it should
  stop.
- 429 responses are problem+json with a correct `Retry-After`.
- Health and metrics endpoints are exempt, so orchestrator probes cannot be
  throttled into restarting healthy instances.
- The bucket table is bounded (`max_keys`) and lock-protected.
- Uvicorn honours `X-Forwarded-For` only from `FORWARDED_ALLOW_IPS`, which is
  set to the platform load balancer's range. Trusting `*` would let any client
  spoof its IP past the limiter.

## Known limit

The store is per process. With N replicas the effective limit is N × the
configured one. The `BucketStore` protocol is the seam. The production
implementation is a Redis Lua script doing the same refill-and-take atomically,
keyed identically. It is not built yet because the current deployment is a
single instance, and running Redis only for this would cost more than it
protects.
