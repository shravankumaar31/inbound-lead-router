# Architecture notes

## Request path

1. `POST /route` validates the body into a `Lead` (Pydantic). Every field is untrusted.
2. `QualificationAgent.run` starts a Claude tool-use loop (max 8 steps). The model chooses tools; the code runs them
   against an `EnrichmentProvider` and records what it learned in an `Enrichment` object.
3. The agent must finish with `submit_qualification` (strict JSON schema). Anything else (API error, refusal,
   `max_tokens`, invalid JSON, no answer) becomes a `rules_fallback` qualification with confidence 0.3.
4. `routing.route` applies guardrails, then YAML rules: hard disqualifiers, review checks, existing accounts, tier C to
   nurture, then segment/territory round-robin. Round-robin counters live in SQLite so they survive restarts.
5. `DecisionStore.save` writes one row with the full result as JSON, so any routing can be audited later.
6. `/route` returns the decision. `/webhooks/lead` also runs the service's sinks.

## Design choices

- **Manual tool loop, not a framework.** About 60 lines, every step visible and testable, with no beta dependency.
- **Deterministic score as a tool.** The model sees the same score RevOps sees and adjusts for intent. The evals
  measure exactly how much that adjustment helps.
- **Guardrails after the model, in code.** Prompts are advice; `routing.py` is enforcement.
- **Asymmetric trust.** A downgrade costs a little pipeline; a false upgrade costs an AE's time and trust in the
  system. So downgrades pass, and upgrades of 2+ tiers go to review.
- **Interfaces at the edges.** `EnrichmentProvider`, `Sink` and `LLMClient` are small protocols, so Clay, HubSpot or a
  different model plug in without touching the core.
- **Haiku by default.** Lead qualification is high-volume classification with short context. Cost per lead is
  tracked on every decision, so a model change is a measured decision.

## Scaling path

| Stage | Change |
|---|---|
| ~1k leads/day | As is: one container, SQLite |
| ~50k leads/day | Postgres for the store; webhook enqueues to Redis/SQS; N workers call `LeadRouter.route` |
| Multi-team | Config per business unit (`LEADROUTER_CONFIG_DIR`); eval set per unit |
| Agent-native ops | Phase 2 MCP server: agents call `route_lead`, `list_needs_review` and work the queue |
