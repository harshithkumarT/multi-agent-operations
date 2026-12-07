"""Prometheus metrics.

Kept in one module so metric names are discoverable and never registered twice.
Label sets are bounded (route templates, not raw paths) to avoid cardinality
blow-ups.
"""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

HTTP_REQUESTS = Counter(
    "http_requests_total",
    "HTTP requests",
    ["method", "route", "status"],
)
HTTP_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency",
    ["method", "route"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)

AGENT_RUNS = Counter(
    "agent_runs_total",
    "Completed agent runs by outcome",
    ["outcome", "route"],
)
AGENT_RUN_LATENCY = Histogram(
    "agent_run_duration_seconds",
    "End-to-end agent run latency",
    buckets=(0.5, 1, 2, 4, 8, 15, 30, 60),
)
AGENT_STEP_LATENCY = Histogram(
    "agent_step_duration_seconds",
    "Latency of a single pipeline step",
    ["step"],
    buckets=(0.005, 0.05, 0.25, 0.5, 1, 2, 5, 10, 20),
)
GUARDRAIL_TRIGGERS = Counter(
    "agent_guardrail_triggers_total",
    "Guardrail rules that overrode the model's proposed action",
    ["rule"],
)
LLM_TOKENS = Counter(
    "llm_tokens_total",
    "LLM tokens consumed",
    ["model", "kind"],
)
RUN_QUEUE_DEPTH = Gauge(
    "agent_run_queue_depth",
    "Runs waiting to be picked up by a worker",
)
