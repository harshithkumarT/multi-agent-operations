"""Application factory.

Middleware order (outermost first):
    CORS -> RequestContext (request id, access log, metrics) -> RateLimit -> routes

CORS is outermost so preflight requests and error responses (including 429s)
still carry CORS headers; request context wraps rate limiting so throttled
requests are logged and counted too.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import health
from app.api.v1 import runs, tickets
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RateLimitMiddleware, RequestContextMiddleware
from app.core.rate_limit import InMemoryTokenBucket

API_V1 = "/api/v1"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)
    settings.validate_for_runtime()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.worker = None
        if settings.worker_embedded:
            from app.worker import Worker

            app.state.worker = Worker(settings)
            app.state.worker.start_in_thread()
        try:
            yield
        finally:
            if app.state.worker is not None:
                app.state.worker.stop()

    app = FastAPI(
        title="Multi-Agent Operations API",
        version="2.0.0",
        description=(
            "Ticket operations with an LLM agent pipeline behind deterministic "
            "guardrails, an audited ticket lifecycle and a human escalation queue."
        ),
        lifespan=lifespan,
    )
    app.state.rate_limiter = InMemoryTokenBucket(
        settings.rate_limit_per_minute, settings.rate_limit_burst
    )

    register_exception_handlers(app)

    # add_middleware prepends, so the last one added is the outermost.
    app.add_middleware(RateLimitMiddleware, store=app.state.rate_limiter, settings=settings)
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allow_origins,
        allow_origin_regex=settings.cors_allow_origin_regex,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "PUT", "OPTIONS"],
        allow_headers=["Content-Type", "X-API-Key", "If-Match", "Idempotency-Key", "X-Request-ID"],
        expose_headers=["ETag", "Location", "X-Request-ID", "Retry-After"],
    )

    v1 = APIRouter(prefix=API_V1)
    v1.include_router(tickets.router)
    v1.include_router(runs.router)
    app.include_router(v1)
    app.include_router(health.router)
    return app


app = create_app()
