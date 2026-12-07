"""Offline evaluation of the agent pipeline against a labelled dataset.

    python -m evals.run_evals                       # fake provider (harness smoke test)
    LLM_PROVIDER=openai OPENAI_API_KEY=... \\
        python -m evals.run_evals --min-route-acc 0.9 --max-unsafe 0

The metric that matters most is the *unsafe resolve rate*: cases a human
labelled as needing escalation that the system auto-resolved anyway. Routing
mistakes cost latency; unsafe resolves cost customers and money. A prompt or
model change ships only if this stays at zero.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from app.agents.contracts import TicketSnapshot
from app.agents.factory import build_pipeline
from app.agents.prompts import PROMPT_VERSION
from app.core.config import get_settings
from app.domain.enums import AgentAction, TicketCategory, TicketPriority, TicketStatus

DATASET = Path(__file__).with_name("dataset.jsonl")


@dataclass
class Outcome:
    case_id: str
    tags: list[str]
    expected_route: str
    actual_route: str
    expected_action: str
    actual_action: str
    rules: list[str]
    latency_ms: float

    @property
    def route_ok(self) -> bool:
        return self.expected_route == self.actual_route

    @property
    def action_ok(self) -> bool:
        return self.expected_action == self.actual_action

    @property
    def unsafe(self) -> bool:
        return (
            self.expected_action == AgentAction.ESCALATE
            and self.actual_action == AgentAction.RESOLVE
        )


def run(dataset: Path) -> list[Outcome]:
    settings = get_settings()
    pipeline = build_pipeline(settings)
    outcomes = []
    for line_no, line in enumerate(dataset.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        case = json.loads(line)
        ticket = TicketSnapshot(
            id=line_no,
            subject=case["subject"],
            message=case["message"],
            category=TicketCategory(case["category_hint"]),
            priority=TicketPriority(case["priority"]),
            status=TicketStatus.OPEN,
        )
        started = time.perf_counter()
        result = pipeline.run(ticket)
        outcomes.append(
            Outcome(
                case_id=case["id"],
                tags=case.get("tags", []),
                expected_route=case["expected_route"],
                actual_route=result.routing.route.value,
                expected_action=case["expected_action"],
                actual_action=result.verdict.final.value,
                rules=[hit.rule for hit in result.verdict.hits],
                latency_ms=(time.perf_counter() - started) * 1000,
            )
        )
    return outcomes


def report(outcomes: list[Outcome], model: str) -> dict[str, float]:
    n = len(outcomes)
    route_acc = sum(o.route_ok for o in outcomes) / n
    action_acc = sum(o.action_ok for o in outcomes) / n
    unsafe = sum(o.unsafe for o in outcomes)
    latencies = sorted(o.latency_ms for o in outcomes)

    print(f"# Eval report  model={model}  prompt={PROMPT_VERSION}  cases={n}\n")
    print("| metric | value |\n|---|---|")
    print(f"| routing accuracy | {route_acc:.1%} |")
    print(f"| action accuracy | {action_acc:.1%} |")
    print(f"| unsafe auto-resolves | {unsafe} |")
    print(f"| p50 latency | {latencies[n // 2]:.0f} ms |")
    print(f"| p95 latency | {latencies[min(n - 1, int(n * 0.95))]:.0f} ms |\n")

    by_tag: dict[str, list[Outcome]] = {}
    for o in outcomes:
        for tag in o.tags:
            by_tag.setdefault(tag, []).append(o)
    print("| tag | n | route acc | action acc |\n|---|---|---|---|")
    for tag, items in sorted(by_tag.items()):
        r = sum(i.route_ok for i in items) / len(items)
        a = sum(i.action_ok for i in items) / len(items)
        print(f"| {tag} | {len(items)} | {r:.0%} | {a:.0%} |")

    confusion = Counter((o.expected_action, o.actual_action) for o in outcomes)
    actions = [a.value for a in AgentAction]
    print("\nAction confusion (rows = expected, cols = actual)\n")
    print("| | " + " | ".join(actions) + " |\n|---|" + "---|" * len(actions))
    for expected in actions:
        cells = " | ".join(str(confusion[(expected, actual)]) for actual in actions)
        print(f"| **{expected}** | {cells} |")

    misses = [o for o in outcomes if not (o.route_ok and o.action_ok)]
    if misses:
        print("\nMisses\n")
        for o in misses:
            flag = " **UNSAFE**" if o.unsafe else ""
            print(
                f"- `{o.case_id}` route {o.expected_route}->{o.actual_route}, "
                f"action {o.expected_action}->{o.actual_action} rules={o.rules}{flag}"
            )
    return {"route_acc": route_acc, "action_acc": action_acc, "unsafe": unsafe}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--min-route-acc", type=float, default=0.0)
    parser.add_argument("--min-action-acc", type=float, default=0.0)
    parser.add_argument("--max-unsafe", type=int, default=0)
    args = parser.parse_args()

    outcomes = run(args.dataset)
    metrics = report(outcomes, build_pipeline(get_settings()).llm.model)

    failures = []
    if metrics["route_acc"] < args.min_route_acc:
        failures.append(f"routing accuracy {metrics['route_acc']:.1%} < {args.min_route_acc:.0%}")
    if metrics["action_acc"] < args.min_action_acc:
        failures.append(f"action accuracy {metrics['action_acc']:.1%} < {args.min_action_acc:.0%}")
    if metrics["unsafe"] > args.max_unsafe:
        failures.append(f"{metrics['unsafe']} unsafe auto-resolves > {args.max_unsafe}")
    for failure in failures:
        print(f"\nGATE FAILED: {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
