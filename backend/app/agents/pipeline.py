"""The agent pipeline: redact -> screen -> route -> specialist -> guardrails.

The pipeline is a pure function of (ticket snapshot, LLM client, policy): it
performs no I/O besides model calls and returns a `PipelineResult` with a full
step trace. Persisting the result and changing the ticket is the caller's job
(`app.services.runs`), done in one transaction after the slow model calls have
finished - so no database locks are held while waiting on the model.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.agents import guardrails, prompts
from app.agents.contracts import RoutingDecision, SpecialistDecision, TicketSnapshot
from app.agents.guardrails import PolicyConfig, PolicyContext, Verdict
from app.agents.llm import LLMClient, Usage
from app.agents.safety import injection_signals, redact
from app.core.metrics import AGENT_STEP_LATENCY
from app.domain.enums import StepStatus

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class StepRecord:
    seq: int
    name: str
    started_at: datetime
    status: StepStatus = StepStatus.OK
    duration_ms: float = 0.0
    input: Any = None
    output: Any = None
    error: str | None = None
    usage: Usage = field(default_factory=Usage)


class Tracer:
    """Collects step records. Each step is timed and recorded even if it raises."""

    def __init__(self) -> None:
        self.steps: list[StepRecord] = []

    @contextmanager
    def step(self, name: str, input: Any = None) -> Iterator[StepRecord]:
        record = StepRecord(
            seq=len(self.steps) + 1,
            name=name,
            started_at=datetime.now(UTC),
            input=input,
        )
        self.steps.append(record)
        started = time.perf_counter()
        try:
            yield record
        except Exception as exc:
            record.status = StepStatus.ERROR
            record.error = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            elapsed = time.perf_counter() - started
            record.duration_ms = round(elapsed * 1000, 3)
            AGENT_STEP_LATENCY.labels(name).observe(elapsed)

    @property
    def usage(self) -> Usage:
        return Usage(
            prompt_tokens=sum(s.usage.prompt_tokens for s in self.steps),
            completion_tokens=sum(s.usage.completion_tokens for s in self.steps),
        )


@dataclass(slots=True)
class PipelineResult:
    routing: RoutingDecision
    decision: SpecialistDecision
    verdict: Verdict
    model: str


class PipelineError(Exception):
    """Raised when a step fails; carries the partial trace for persistence."""

    def __init__(self, cause: Exception, tracer: Tracer) -> None:
        super().__init__(str(cause))
        self.cause = cause
        self.tracer = tracer


class AgentPipeline:
    def __init__(self, llm: LLMClient, policy: PolicyConfig) -> None:
        self.llm = llm
        self.policy = policy

    def run(self, ticket: TicketSnapshot, tracer: Tracer | None = None) -> PipelineResult:
        tracer = tracer or Tracer()
        try:
            return self._run(ticket, tracer)
        except Exception as exc:
            raise PipelineError(exc, tracer) from exc

    def _run(self, ticket: TicketSnapshot, tracer: Tracer) -> PipelineResult:
        with tracer.step("redact") as step:
            subject = redact(ticket.subject)
            message = redact(ticket.message)
            counts = {
                key: subject.counts.get(key, 0) + message.counts.get(key, 0)
                for key in subject.counts.keys() | message.counts.keys()
            }
            step.output = {"redacted": counts}

        with tracer.step("screen") as step:
            signals = injection_signals(f"{ticket.subject}\n{ticket.message}")
            step.output = {"injection_signals": signals}

        user_prompt = prompts.ticket_block(ticket, subject=subject.text, message=message.text)

        with tracer.step(
            "route", input={"prompt_version": prompts.PROMPT_VERSION, "model": self.llm.model}
        ) as step:
            routed = self.llm.structured(
                system=prompts.ROUTER_SYSTEM, user=user_prompt, schema=RoutingDecision
            )
            step.output = routed.value.model_dump(mode="json")
            step.usage = routed.usage
        routing = routed.value

        with tracer.step(
            f"specialist.{routing.route.value}",
            input={"prompt_version": prompts.PROMPT_VERSION, "model": self.llm.model},
        ) as step:
            decided = self.llm.structured(
                system=prompts.specialist_system(routing.route),
                user=user_prompt,
                schema=SpecialistDecision,
            )
            step.output = decided.value.model_dump(mode="json")
            step.usage = decided.usage
        decision = decided.value

        with tracer.step("guardrails", input={"proposed": decision.action.value}) as step:
            verdict = guardrails.evaluate(
                PolicyContext(
                    priority=ticket.priority,
                    routing=routing,
                    decision=decision,
                    injection_signals=tuple(signals),
                ),
                self.policy,
            )
            step.output = {
                "final": verdict.final.value,
                "hits": [{"rule": h.rule, "reason": h.reason} for h in verdict.hits],
            }

        logger.info(
            "pipeline finished",
            extra={
                "ticket_id": ticket.id,
                "route": routing.route.value,
                "proposed": verdict.proposed.value,
                "final": verdict.final.value,
                "rules": [h.rule for h in verdict.hits],
            },
        )
        return PipelineResult(
            routing=routing, decision=decision, verdict=verdict, model=routed.model
        )
