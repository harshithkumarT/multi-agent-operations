"""Typed contracts between the pipeline and the model.

The model is asked for JSON matching these schemas (OpenAI structured outputs,
strict mode), and the response is validated again with pydantic. Nothing
downstream ever parses free text, which is what the v1 `Recommended Action:`
string-splitting did.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.enums import AgentAction, Specialist, TicketCategory, TicketPriority, TicketStatus


class _LLMOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RoutingDecision(_LLMOutput):
    route: Specialist = Field(description="Specialist team that should own the ticket")
    confidence: float = Field(description="Probability in [0, 1] that the route is correct")
    rationale: str = Field(description="One sentence explaining the choice")

    # Range is enforced here rather than as JSON-schema min/max so the schema
    # stays within what every structured-output backend accepts.
    @field_validator("confidence")
    @classmethod
    def _clamp(cls, value: float) -> float:
        return min(1.0, max(0.0, value))


class SpecialistDecision(_LLMOutput):
    action: AgentAction = Field(description="Proposed next action")
    confidence: float = Field(description="Probability in [0, 1] that the action is correct")
    customer_reply: str = Field(description="Reply to send to the customer; empty if escalating")
    internal_note: str = Field(description="Short note for the human team")

    @field_validator("confidence")
    @classmethod
    def _clamp(cls, value: float) -> float:
        return min(1.0, max(0.0, value))


@dataclass(frozen=True, slots=True)
class TicketSnapshot:
    """Immutable copy of the fields the pipeline reads. The pipeline never sees
    an ORM object, so it cannot lazily hit the database or mutate state."""

    id: int
    subject: str
    message: str
    category: TicketCategory
    priority: TicketPriority
    status: TicketStatus

    def as_prompt_fields(self) -> dict[str, Any]:
        return {
            "ticket_id": self.id,
            "category_hint": self.category.value,
            "priority": self.priority.value,
            "subject": self.subject,
            "message": self.message,
        }
