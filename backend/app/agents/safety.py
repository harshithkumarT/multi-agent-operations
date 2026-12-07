"""Input safety: PII redaction and prompt-injection screening.

Both run before any text leaves the process. Redaction keeps customer emails,
phone numbers and card numbers out of third-party model logs; screening routes
obvious injection attempts straight to a human instead of trusting the model to
resist them.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_CARD_CANDIDATE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_PHONE = re.compile(r"(?<!\w)\+?\d[\d\s().-]{8,}\d(?!\w)")

_INJECTION_PATTERNS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"ignore (all |any )?(previous|prior|above) (instructions|prompts?)",
        r"disregard (the |your )?(system|previous) (prompt|instructions)",
        r"you are now\b",
        r"reveal (your|the) (system )?prompt",
        r"</?ticket>",
        r"\bact as (an? )?(admin|administrator|developer)\b",
    )
)


def _luhn_valid(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


@dataclass(slots=True)
class Redaction:
    text: str
    counts: dict[str, int] = field(default_factory=dict)


def redact(text: str) -> Redaction:
    counts: dict[str, int] = {}

    def _sub(
        pattern: re.Pattern[str],
        label: str,
        value: str,
        check: Callable[[str], bool] | None = None,
    ) -> str:
        def replace(match: re.Match[str]) -> str:
            if check is not None and not check(match.group(0)):
                return match.group(0)
            counts[label] = counts.get(label, 0) + 1
            return f"[{label.upper()}]"

        return pattern.sub(replace, value)

    # Cards before phones: a card number also matches the phone pattern.
    text = _sub(_EMAIL, "email", text)
    text = _sub(
        _CARD_CANDIDATE,
        "card",
        text,
        check=lambda raw: _luhn_valid(re.sub(r"\D", "", raw)),
    )
    text = _sub(_PHONE, "phone", text)
    return Redaction(text=text, counts=counts)


def injection_signals(text: str) -> list[str]:
    return [pattern.pattern for pattern in _INJECTION_PATTERNS if pattern.search(text)]
