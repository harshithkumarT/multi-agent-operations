# ADR 0005: The model proposes, deterministic policy decides

- Status: accepted
- Date: 2026-12-06

## Context

v1 asked the model for free text such as `Recommended Action: Resolve`, then
string-split the reply to find the action. It had these weaknesses:

- Formatting drift (`Resolve.`, `**Resolve**`, a missing marker) caused a
  crash (`.strip()` on `None`) or a silent escalation.
- Nothing stopped the model resolving an urgent ticket, promising a refund, or
  obeying instructions planted in the ticket text.
- There was no way to measure whether a prompt change made things better or
  worse.

## Decision

1. **Structured outputs.** Router and specialists return JSON constrained by a
   strict JSON schema (`RoutingDecision`, `SpecialistDecision`), and pydantic
   validates it again. A schema violation is a typed, non-retryable `LLMError`,
   never a parse heuristic.
2. **Guardrails decide the final action.** `agents/guardrails.py` is an ordered
   list of pure rules (prompt injection, low routing confidence, urgent tickets
   need a human, low resolve confidence, empty reply, money commitment). Every
   rule that fires is stored on the run and shown in the UI.
3. **Rules are monotonic.** They can only move the outcome towards
   `escalate`. A property test asserts that no input turns an escalation into a
   resolution.
4. **Input hygiene before any model call.** PII (emails, phone numbers,
   Luhn-valid card numbers) is redacted, so it never reaches the provider's
   logs. Ticket text is passed as JSON inside `<ticket>` delimiters and treated
   as data. Known injection patterns are screened deterministically.
5. **The provider is behind an interface.** `LLMClient` has an OpenAI
   implementation and a deterministic `FakeLLM`. The fake makes the whole
   system testable offline, and failures can be injected per call (timeouts,
   refusals, schema errors).
6. **Offline evals gate changes.** `evals/` holds a labelled dataset and a
   runner that reports routing and action accuracy, a confusion matrix, per-tag
   breakdowns and the **unsafe auto-resolve count**: escalation-worthy tickets
   the system closed. A prompt or model change ships only if that count stays
   at 0. Every step records `PROMPT_VERSION`, so production behaviour can be
   tied to a prompt revision.

## Consequences

- Some tickets a strong model could have resolved get escalated. That trade is
  deliberate: a false escalation costs a few minutes of agent time, while a
  false resolution costs a customer.
- Thresholds (`ROUTER_MIN_CONFIDENCE`, `RESOLVE_MIN_CONFIDENCE`) are
  configuration, and should be tuned from eval and production data, not
  guessed.
- Self-reported model confidence is a weak signal. The next steps are logprob-
  based calibration and a small held-out set of real tickets, to measure drift.
