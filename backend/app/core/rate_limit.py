"""Token bucket rate limiting.

The limiter is keyed by API key when present, otherwise by client IP. The
in-memory store is correct for a single process. Running several API replicas
needs a shared store (Redis `INCR` + `EXPIRE`, or a Lua token bucket); the
`BucketStore` protocol is the seam for that, see docs/adr/0004-rate-limiting.md.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Protocol


@dataclass(slots=True)
class Decision:
    allowed: bool
    remaining: int
    retry_after_seconds: float


class BucketStore(Protocol):
    def take(self, key: str, now: float) -> Decision: ...

    def reset(self) -> None: ...


class InMemoryTokenBucket:
    def __init__(self, rate_per_minute: int, burst: int, max_keys: int = 50_000) -> None:
        self._refill_per_second = rate_per_minute / 60.0
        self._capacity = float(burst)
        self._max_keys = max_keys
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def take(self, key: str, now: float | None = None) -> Decision:
        now = time.monotonic() if now is None else now
        with self._lock:
            tokens, updated = self._buckets.get(key, (self._capacity, now))
            tokens = min(self._capacity, tokens + (now - updated) * self._refill_per_second)
            if tokens < 1.0:
                self._buckets[key] = (tokens, now)
                wait = (1.0 - tokens) / self._refill_per_second
                return Decision(allowed=False, remaining=0, retry_after_seconds=wait)
            tokens -= 1.0
            if len(self._buckets) >= self._max_keys and key not in self._buckets:
                # Bound memory under key-spraying: drop the oldest entry.
                self._buckets.pop(next(iter(self._buckets)))
            self._buckets[key] = (tokens, now)
            return Decision(allowed=True, remaining=int(tokens), retry_after_seconds=0.0)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
