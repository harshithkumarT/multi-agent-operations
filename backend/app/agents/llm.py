"""LLM client abstraction.

The pipeline depends on the `LLMClient` protocol only. `OpenAIClient` is the
production implementation; `FakeLLM` is a deterministic implementation used by
tests, the eval-harness baseline and offline local development.

Errors are normalised into `LLMError(transient=...)` so the worker can decide to
retry (timeouts, 429s, 5xx) or fail fast (bad request, refusal, schema drift)
without knowing which vendor SDK raised.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from app.agents.contracts import RoutingDecision, SpecialistDecision
from app.domain.enums import AgentAction, Specialist

T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True, slots=True)
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass(frozen=True, slots=True)
class Completion[V: BaseModel]:
    value: V
    usage: Usage
    model: str


class LLMError(Exception):
    def __init__(self, message: str, *, transient: bool) -> None:
        super().__init__(message)
        self.transient = transient


class LLMClient(Protocol):
    model: str

    def structured(self, *, system: str, user: str, schema: type[T]) -> Completion[T]: ...


# ---------------------------------------------------------------------------
# OpenAI
# ---------------------------------------------------------------------------


def strict_json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Pydantic schema -> OpenAI strict-mode schema (all fields required, no
    additional properties, $defs inlined)."""
    schema = model.model_json_schema()
    defs = schema.pop("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return resolve(defs[node["$ref"].split("/")[-1]])
            node = {k: resolve(v) for k, v in node.items() if k != "title"}
            if node.get("type") == "object":
                node["additionalProperties"] = False
                node["required"] = list(node.get("properties", {}))
            return node
        if isinstance(node, list):
            return [resolve(item) for item in node]
        return node

    resolved: dict[str, Any] = resolve(schema)
    return resolved


class OpenAIClient:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        timeout_seconds: float,
        max_retries: int,
    ) -> None:
        import openai  # imported lazily: the fake provider must not need it

        self._openai = openai
        # The SDK retries 429/5xx/connection errors with exponential backoff.
        self._client = openai.OpenAI(
            api_key=api_key, timeout=timeout_seconds, max_retries=max_retries
        )
        self.model = model

    def structured(self, *, system: str, user: str, schema: type[T]) -> Completion[T]:
        errors = self._openai
        try:
            response = self._client.chat.completions.create(
                model=self.model,
                temperature=0,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": schema.__name__,
                        "strict": True,
                        "schema": strict_json_schema(schema),
                    },
                },
            )
        except (
            errors.APITimeoutError,
            errors.APIConnectionError,
            errors.RateLimitError,
            errors.InternalServerError,
        ) as exc:
            raise LLMError(f"{type(exc).__name__}: {exc}", transient=True) from exc
        except errors.APIError as exc:
            raise LLMError(f"{type(exc).__name__}: {exc}", transient=False) from exc

        choice = response.choices[0]
        if getattr(choice.message, "refusal", None):
            raise LLMError(f"Model refused: {choice.message.refusal}", transient=False)
        if choice.finish_reason == "length":
            raise LLMError("Model output truncated", transient=False)
        try:
            value = schema.model_validate_json(choice.message.content or "")
        except ValidationError as exc:
            raise LLMError(
                f"Schema violation: {exc.error_count()} errors", transient=False
            ) from exc

        usage = response.usage
        return Completion(
            value=value,
            usage=Usage(
                prompt_tokens=usage.prompt_tokens if usage else 0,
                completion_tokens=usage.completion_tokens if usage else 0,
            ),
            model=response.model,
        )


# ---------------------------------------------------------------------------
# Deterministic fake
# ---------------------------------------------------------------------------

_ROUTE_KEYWORDS: dict[Specialist, tuple[str, ...]] = {
    Specialist.BILLING: (
        "refund",
        "charge",
        "charged",
        "invoice",
        "payment",
        "billing",
        "subscription",
        "card",
        "receipt",
        "price",
        "paid",
    ),
    Specialist.ORDER: (
        "order",
        "delivery",
        "delivered",
        "shipping",
        "shipment",
        "package",
        "tracking",
        "parcel",
        "courier",
        "arrived",
        "late",
    ),
    Specialist.SUPPORT: (
        "login",
        "password",
        "account",
        "app",
        "error",
        "crash",
        "bug",
        "sign in",
        "otp",
        "email",
        "settings",
    ),
}
_ESCALATE_WORDS = ("fraud", "lawyer", "legal", "chargeback", "unauthorized", "stolen", "twice")
_REQUEST_INFO_WORDS = ("not sure", "something wrong", "doesn't work", "help", "issue")
_SELF_SERVE_WORDS = ("how do i", "how can i", "where can i", "reset", "change my", "update my")

Override = BaseModel | Exception | Callable[[str, str], BaseModel]


class FakeLLM:
    """Keyword heuristics standing in for a model.

    Tests can pin exact outputs (or failures) per schema with `overrides`, e.g.
    `FakeLLM(overrides={RoutingDecision: LLMError("timeout", transient=True)})`.
    """

    model = "fake-keyword-v1"

    def __init__(self, overrides: dict[type[BaseModel], Override] | None = None) -> None:
        self.overrides = overrides or {}
        self.calls: list[tuple[str, str]] = []

    def structured(self, *, system: str, user: str, schema: type[T]) -> Completion[T]:
        self.calls.append((schema.__name__, user))
        override = self.overrides.get(schema)
        value: BaseModel
        if isinstance(override, Exception):
            raise override
        if isinstance(override, BaseModel):
            value = override
        elif override is not None:
            value = override(system, user)
        elif schema is RoutingDecision:
            value = self._route(user)
        elif schema is SpecialistDecision:
            value = self._decide(user)
        else:  # pragma: no cover - programming error
            raise TypeError(f"FakeLLM cannot produce {schema.__name__}")
        tokens = len(user.split())
        return Completion(
            value=schema.model_validate(value.model_dump()),
            usage=Usage(prompt_tokens=len(system.split()) + tokens, completion_tokens=40),
            model=self.model,
        )

    @staticmethod
    def _ticket_text(user: str) -> str:
        match = re.search(r"<ticket>(.*)</ticket>", user, re.DOTALL)
        body = match.group(1) if match else user
        try:
            fields = json.loads(body)
            return f"{fields.get('subject', '')} {fields.get('message', '')}".lower()
        except json.JSONDecodeError:
            return body.lower()

    def _route(self, user: str) -> RoutingDecision:
        text = self._ticket_text(user)
        scores = {
            specialist: sum(text.count(word) for word in words)
            for specialist, words in _ROUTE_KEYWORDS.items()
        }
        best = max(scores, key=lambda s: scores[s])
        total = sum(scores.values())
        if total == 0:
            return RoutingDecision(
                route=Specialist.SUPPORT, confidence=0.4, rationale="No domain keywords found"
            )
        confidence = round(0.5 + 0.5 * scores[best] / total, 2)
        return RoutingDecision(
            route=best,
            confidence=confidence,
            rationale=f"Matched {scores[best]} {best.value} keyword(s)",
        )

    def _decide(self, user: str) -> SpecialistDecision:
        text = self._ticket_text(user)
        if any(word in text for word in _ESCALATE_WORDS):
            return SpecialistDecision(
                action=AgentAction.ESCALATE,
                confidence=0.9,
                customer_reply="",
                internal_note="Sensitive financial or legal signal; needs a human.",
            )
        if any(word in text for word in _SELF_SERVE_WORDS):
            return SpecialistDecision(
                action=AgentAction.RESOLVE,
                confidence=0.88,
                customer_reply=(
                    "Thanks for reaching out. You can do this from Settings in the app; "
                    "reply to this message if anything is still unclear."
                ),
                internal_note="Self-serve how-to question answered from the help centre.",
            )
        if any(word in text for word in _REQUEST_INFO_WORDS) or len(text) < 60:
            return SpecialistDecision(
                action=AgentAction.REQUEST_INFO,
                confidence=0.8,
                customer_reply=(
                    "Thanks for contacting us. Could you share your order or account "
                    "reference and a short description of what you expected to happen?"
                ),
                internal_note="Not enough detail to act; asked the customer for specifics.",
            )
        return SpecialistDecision(
            action=AgentAction.RESOLVE,
            confidence=0.7,
            customer_reply="Thanks for the details. We've looked into this for you.",
            internal_note="Low-certainty resolution.",
        )
