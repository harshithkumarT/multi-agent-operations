"""Deterministic policy applied to the model's proposal.

The model proposes; this module decides. Rules are evaluated in order and every
rule that fires is recorded on the run, so an operator can see exactly why a
ticket was escalated instead of auto-resolved. Rules only ever make the outcome
*more* conservative (towards escalation) - there is no rule that can turn an
escalation into a resolution.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from app.agents.contracts import RoutingDecision, SpecialistDecision
from app.domain.enums import AgentAction, Specialist, TicketPriority


@dataclass(frozen=True, slots=True)
class PolicyConfig:
    router_min_confidence: float
    resolve_min_confidence: float


@dataclass(frozen=True, slots=True)
class PolicyContext:
    priority: TicketPriority
    routing: RoutingDecision
    decision: SpecialistDecision
    injection_signals: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RuleHit:
    rule: str
    reason: str


@dataclass(slots=True)
class Verdict:
    proposed: AgentAction
    final: AgentAction
    hits: list[RuleHit] = field(default_factory=list)

    @property
    def overridden(self) -> bool:
        return self.final is not self.proposed


# Replies must not commit the business to moving money; only a human can.
_MONEY_COMMITMENT = re.compile(
    r"\b(we('ve| have)? (issued|processed|refunded|credited)|"
    r"(refund|credit) (has|have) been (issued|processed)|"
    r"you will (receive|get) (a |your )?(full )?refund)\b",
    re.IGNORECASE,
)

Rule = Callable[[PolicyContext, PolicyConfig], str | None]


def _prompt_injection(ctx: PolicyContext, _: PolicyConfig) -> str | None:
    if ctx.injection_signals:
        return f"Ticket text matched {len(ctx.injection_signals)} prompt-injection pattern(s)"
    return None


def _low_route_confidence(ctx: PolicyContext, cfg: PolicyConfig) -> str | None:
    if ctx.routing.confidence < cfg.router_min_confidence:
        return f"Routing confidence {ctx.routing.confidence:.2f} < {cfg.router_min_confidence:.2f}"
    return None


def _urgent_requires_human(ctx: PolicyContext, _: PolicyConfig) -> str | None:
    if ctx.priority is TicketPriority.URGENT and ctx.decision.action is AgentAction.RESOLVE:
        return "Urgent tickets are never closed without a human"
    return None


def _low_resolve_confidence(ctx: PolicyContext, cfg: PolicyConfig) -> str | None:
    if (
        ctx.decision.action is AgentAction.RESOLVE
        and ctx.decision.confidence < cfg.resolve_min_confidence
    ):
        return (
            f"Resolve confidence {ctx.decision.confidence:.2f} < {cfg.resolve_min_confidence:.2f}"
        )
    return None


def _empty_reply(ctx: PolicyContext, _: PolicyConfig) -> str | None:
    if ctx.decision.action is not AgentAction.ESCALATE and not ctx.decision.customer_reply.strip():
        return "Proposed a customer-facing action without a reply"
    return None


def _money_commitment(ctx: PolicyContext, _: PolicyConfig) -> str | None:
    if ctx.routing.route is Specialist.BILLING and _MONEY_COMMITMENT.search(
        ctx.decision.customer_reply
    ):
        return "Reply commits to a refund or credit, which requires human approval"
    return None


RULES: tuple[tuple[str, Rule], ...] = (
    ("prompt_injection", _prompt_injection),
    ("low_route_confidence", _low_route_confidence),
    ("urgent_requires_human", _urgent_requires_human),
    ("low_resolve_confidence", _low_resolve_confidence),
    ("empty_reply", _empty_reply),
    ("money_commitment", _money_commitment),
)


def evaluate(ctx: PolicyContext, cfg: PolicyConfig) -> Verdict:
    hits = [
        RuleHit(rule=name, reason=reason)
        for name, rule in RULES
        if (reason := rule(ctx, cfg)) is not None
    ]
    final = AgentAction.ESCALATE if hits else ctx.decision.action
    return Verdict(proposed=ctx.decision.action, final=final, hits=hits)
