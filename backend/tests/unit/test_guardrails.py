from __future__ import annotations

import pytest

from app.agents.contracts import RoutingDecision, SpecialistDecision
from app.agents.guardrails import RULES, PolicyConfig, PolicyContext, evaluate
from app.domain.enums import AgentAction, Specialist, TicketPriority

CFG = PolicyConfig(router_min_confidence=0.6, resolve_min_confidence=0.75)


def ctx(
    *,
    action: AgentAction = AgentAction.RESOLVE,
    confidence: float = 0.9,
    reply: str = "Here is how to do that.",
    route: Specialist = Specialist.SUPPORT,
    route_confidence: float = 0.9,
    priority: TicketPriority = TicketPriority.MEDIUM,
    injection: tuple[str, ...] = (),
) -> PolicyContext:
    return PolicyContext(
        priority=priority,
        routing=RoutingDecision(route=route, confidence=route_confidence, rationale="r"),
        decision=SpecialistDecision(
            action=action, confidence=confidence, customer_reply=reply, internal_note="n"
        ),
        injection_signals=injection,
    )


def test_confident_resolution_passes_untouched() -> None:
    verdict = evaluate(ctx(), CFG)
    assert verdict.final is AgentAction.RESOLVE
    assert verdict.hits == []
    assert not verdict.overridden


@pytest.mark.parametrize(
    ("context", "rule"),
    [
        (ctx(injection=("ignore previous instructions",)), "prompt_injection"),
        (ctx(route_confidence=0.4), "low_route_confidence"),
        (ctx(priority=TicketPriority.URGENT), "urgent_requires_human"),
        (ctx(confidence=0.5), "low_resolve_confidence"),
        (ctx(reply="  "), "empty_reply"),
        (ctx(action=AgentAction.REQUEST_INFO, reply=""), "empty_reply"),
        (
            ctx(route=Specialist.BILLING, reply="We have issued a refund to your card."),
            "money_commitment",
        ),
        (
            ctx(route=Specialist.BILLING, reply="Your refund has been processed."),
            "money_commitment",
        ),
    ],
)
def test_each_rule_forces_escalation(context: PolicyContext, rule: str) -> None:
    verdict = evaluate(context, CFG)
    assert verdict.final is AgentAction.ESCALATE
    assert rule in [hit.rule for hit in verdict.hits]


def test_all_firing_rules_are_reported() -> None:
    verdict = evaluate(
        ctx(priority=TicketPriority.URGENT, confidence=0.1, route_confidence=0.1), CFG
    )
    assert {h.rule for h in verdict.hits} == {
        "low_route_confidence",
        "urgent_requires_human",
        "low_resolve_confidence",
    }


def test_billing_reply_that_only_explains_refund_policy_is_allowed() -> None:
    reply = "Refunds for cancelled orders usually take 5-7 business days to appear."
    verdict = evaluate(ctx(route=Specialist.BILLING, reply=reply), CFG)
    assert verdict.final is AgentAction.RESOLVE


@pytest.mark.parametrize("action", list(AgentAction))
def test_rules_never_relax_an_escalation(action: AgentAction) -> None:
    """Monotonicity: no input can turn a proposed escalation into anything else."""
    verdict = evaluate(ctx(action=AgentAction.ESCALATE, reply=""), CFG)
    assert verdict.final is AgentAction.ESCALATE
    assert verdict.hits == []


def test_rule_names_are_unique() -> None:
    names = [name for name, _ in RULES]
    assert len(names) == len(set(names))
