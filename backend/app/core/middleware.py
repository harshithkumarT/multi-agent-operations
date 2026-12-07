"""HTTP middleware: request correlation, access logging, metrics, rate limiting.

Written as pure ASGI middleware rather than `@app.middleware("http")` so they
do not buffer streaming responses and the order of execution is explicit in
`create_app()`.
"""

from __future__ import annotations

import logging
import math
import time
import uuid

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings
from app.core.errors import PROBLEM_JSON, UnauthorizedError, problem_body
from app.core.logging import request_id_var
from app.core.metrics import HTTP_LATENCY, HTTP_REQUESTS
from app.core.rate_limit import BucketStore
from app.core.security import authenticate

logger = logging.getLogger("http")

_UNMETERED_PATHS = frozenset({"/health/live", "/health/ready", "/metrics"})


def _route_template(scope: Scope) -> str:
    """Path template of the matched route, e.g. /api/v1/tickets/{ticket_id}.

    Used as a metric label instead of the raw path, which would create one time
    series per ticket id. FastAPI keeps included routers nested, so
    `route.path` lacks the router prefixes; the prefix is recovered by rendering
    the route's own template and stripping it from the end of the real path.
    """
    route = scope.get("route")
    template = getattr(route, "path", None)
    if template is None:
        return "unmatched"
    try:
        rendered = template.format(**scope.get("path_params", {}))
    except (KeyError, IndexError):
        return template
    path: str = scope["path"]
    prefix = path[: -len(rendered)] if rendered and path.endswith(rendered) else ""
    return prefix + template


class RequestContextMiddleware:
    """Assigns a request id, logs one line per request, records metrics, and
    turns unhandled exceptions into a problem+json 500.

    Handling the 500 here (rather than in an `Exception` handler, which Starlette
    runs in the outermost ServerErrorMiddleware) keeps it *inside* CORS and
    inside the request-id context, so browsers can read the error and it carries
    the id to grep the logs for.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers") or [])
        incoming = headers.get(b"x-request-id", b"").decode("latin-1")
        request_id = incoming if 0 < len(incoming) <= 128 else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status = 500
        response_started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                status = message["status"]
                response_started = True
                message.setdefault("headers", [])
                message["headers"].append((b"x-request-id", request_id.encode()))
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            logger.exception("unhandled error", extra={"path": scope["path"]})
            if response_started:
                raise  # too late to send a clean error; let the server abort the response
            response = JSONResponse(
                problem_body(500, "internal_error", "An unexpected error occurred", scope["path"]),
                status_code=500,
                media_type=PROBLEM_JSON,
            )
            await response(scope, receive, send_wrapper)
        finally:
            elapsed = time.perf_counter() - started
            path = scope["path"]
            if path not in _UNMETERED_PATHS:
                route = _route_template(scope)
                HTTP_REQUESTS.labels(scope["method"], route, str(status)).inc()
                HTTP_LATENCY.labels(scope["method"], route).observe(elapsed)
                logger.info(
                    "%s %s %s",
                    scope["method"],
                    path,
                    status,
                    extra={"status": status, "duration_ms": round(elapsed * 1000, 2)},
                )
            request_id_var.reset(token)


class RateLimitMiddleware:
    """Token bucket per authenticated principal, per client IP otherwise.

    The bucket key is the *validated* principal, never the raw header: keying
    on the header would hand every made-up key a fresh full bucket, turning the
    limiter off for exactly the traffic it exists to stop (key guessing).
    """

    def __init__(self, app: ASGIApp, store: BucketStore, settings: Settings) -> None:
        self.app = app
        self.store = store
        self.settings = settings

    def _bucket_key(self, request: Request) -> str:
        client = request.client.host if request.client else "unknown"
        api_key = request.headers.get("x-api-key")
        if api_key and self.settings.auth_enabled:
            try:
                return f"principal:{authenticate(api_key, self.settings).name}"
            except UnauthorizedError:
                return f"ip:{client}"
        return f"ip:{client}"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] == "OPTIONS":
            await self.app(scope, receive, send)
            return
        if scope["path"] in _UNMETERED_PATHS:
            await self.app(scope, receive, send)
            return

        decision = self.store.take(self._bucket_key(Request(scope)), time.monotonic())
        if not decision.allowed:
            retry_after = str(max(1, math.ceil(decision.retry_after_seconds)))
            response = JSONResponse(
                problem_body(429, "rate_limited", "Rate limit exceeded", scope["path"]),
                status_code=429,
                media_type=PROBLEM_JSON,
                headers={"Retry-After": retry_after},
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)
