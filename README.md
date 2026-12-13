# Inbound Lead Router

**An AI agent that enriches, qualifies and routes inbound B2B leads in seconds, with guardrails, evals, an n8n workflow, and an MCP server so Claude can work the lead queue.**

![CI](https://github.com/shravankumaar31/inbound-lead-router/actions/workflows/ci.yml/badge.svg)

A demo request lands on your website. Within seconds this router:

1. **Enriches** it. A Claude agent decides which lookups to run: email type, firmographics, website, tech stack.
2. **Qualifies** it. A transparent ICP score from YAML rules, plus the agent's read of *intent* (the part rules can't see).
3. **Routes** it. Segment, territory and round-robin owner come from YAML. Existing customers go to their account owner. An SLA is attached.
4. **Acts**. n8n (or the service itself) alerts the owner in Slack and upserts the contact in the CRM.
5. **Logs** every decision with its inputs, tool calls, score, latency and cost, so RevOps can audit any routing.
6. **Answers questions** through MCP: ask Claude Desktop *"what's in the review queue and why?"* and it reads the same decision log.

It runs end to end in **demo mode with no API key**, so anyone can clone it and see it work in about 60 seconds.

![n8n workflow after a live run: the router call, the Switch, the Slack alert and the HubSpot upsert all succeed](docs/images/n8n-workflow.webp)
<sub>A real run on a laptop: n8n webhook → AI router → Switch on queue → Slack alert → HubSpot upsert, all green.</sub>

---

## See it work

One form submission ends up in two places within seconds.

**Slack: the owner is alerted, with the reasons and the SLA**

![Slack alert: Tier A lead for elena.rossi, SLA 5 min, with ICP score and reasons](docs/images/slack-alert.webp)

**HubSpot: the contact is created with title and company, linked to the account**

![HubSpot contact record for Sarah Lee, VP Revenue Operations at Northwind Analytics](docs/images/hubspot-contact.webp)

<sub>All companies and people are fictional test data. Slack and HubSpot run on their free plans; n8n is the free self-hosted edition.</sub>

## Why this exists

Speed-to-lead decides inbound conversion, yet most routing is either a brittle if/else chain in a CRM or a manual triage queue. Pure rules miss intent. Pure LLMs are expensive, hard to audit, and easy to fool. This project splits the work:

| Layer | Owned by | Why |
|---|---|---|
| ICP score, territories, owners, SLAs | **YAML** (`config/`) | RevOps can change routing without a deploy, and every score is explainable |
| Which enrichment to run, reading intent | **Claude agent** (`agent.py`) | Catches job seekers, vendors pitching, and urgent buyers that firmographics hide |
| Hard disqualifiers, review queue, upgrade limits | **Code guardrails** (`routing.py`) | Model output can't override hard rules, and big jumps need a human |
| Trigger, Slack, CRM | **n8n** (`n8n/`) | Ops teams can rewire the integrations visually |

## Architecture

```mermaid
flowchart LR
    F[Web form] -->|POST| W[n8n Webhook]
    W -->|POST /route| SVC
    subgraph SVC[leadrouter service: FastAPI]
        A[Claude agent<br/>tool-use loop] -->|tools| T[classify_email<br/>lookup_company<br/>fetch_website<br/>detect_tech<br/>score_against_icp]
        A --> G[Guardrails +<br/>YAML routing]
        G --> DB[(SQLite<br/>decision log)]
    end
    SVC --> S{n8n Switch<br/>on queue}
    S -->|sales| SL[Slack: alert owner] --> HS[HubSpot upsert]
    S -->|needs_review| RV[Slack: review queue]
    S -->|nurture| HS
    S -->|disqualified| NO[Log only]
    CD[Claude Desktop /<br/>Claude Code] <-->|MCP stdio| M[leadrouter mcp]
    M --> SVC
```

## Quickstart (60 seconds, no API key)

```bash
git clone https://github.com/shravankumaar31/inbound-lead-router && cd inbound-lead-router
uv sync
uv run leadrouter run fixtures/leads.json      # route 8 sample leads
uv run leadrouter eval                          # score against 40 hand-labeled leads
uv run leadrouter serve                         # API at http://127.0.0.1:8000/docs
```

```bash
curl -s -X POST localhost:8000/route -H 'content-type: application/json' -d @fixtures/one_lead.json
```

With no API key the router uses a **scripted rules agent**: same tools, same loop, but it never reads the lead's message. That makes it a useful baseline (see Evals).

### Run with Claude

```bash
export ANTHROPIC_API_KEY=...            # or: ant auth login, then LEADROUTER_DEMO=0
uv run leadrouter eval --live           # same 40 leads, now with the real agent
```

The model defaults to `claude-haiku-5-5` (fast and cheap for high-volume classification). Change it with `LEADROUTER_MODEL`. Set `LEADROUTER_PROVIDER=http` to fetch each lead's real website for the summary and tech detection.

### Full stack with n8n

```bash
docker compose up --build      # router on :8000, n8n on :5678
```

Then import `n8n/inbound-lead-router.json` (steps in [docs/n8n-setup.md](docs/n8n-setup.md)). Tested end to end on macOS (Apple Silicon) with Docker Desktop, the free self-hosted n8n, a free Slack workspace and the free HubSpot CRM.

## The agent

`QualificationAgent` runs a manual Claude tool-use loop (`src/leadrouter/agent.py`):

- **Tools:** `classify_email_type`, `lookup_company`, `fetch_website_summary`, `detect_tech_stack`, `score_against_icp`, and a terminal `submit_qualification` with a strict JSON schema.
- **The model decides what to look up.** For a Gmail address whose message says "I'm VP Sales at DataDune (datadune.com)", it can look up `datadune.com`. A rules engine can't do that.
- **Bounded:** at most 8 steps. On an API error, refusal, a bad answer or no answer, it falls back to the rules score and sends the lead to human review, so no lead is ever dropped.
- **Untrusted input:** form fields reach the model as data, and the system prompt says so. More importantly, the guardrails below run in code, *after* the model, which limits what a successful prompt injection can do: it can't override a hard disqualifier, and it can't move a lead more than one tier above its rules score without a human seeing it.

### Guardrails (`routing.py`)

| Rule | Effect |
|---|---|
| Invalid, disposable or competitor email | Always disqualified, whatever the model says |
| Agent confidence < `review_confidence_threshold` | Human review queue |
| Agent upgrades a lead 2+ tiers above the rules score | Human review queue (downgrades are trusted, because a false positive costs an AE's time) |
| Enriched company domain ≠ email domain | Human review queue (identity not verified) |
| Agent failure of any kind | Rules fallback + human review |

## Evals

40 hand-labeled leads (`evals/labeled_leads.json`) cover clean fits, poor fits, spam, competitors, and **4 intent cases** where firmographics and the message disagree. Each lead is graded on tier, queue, and placement (segment + territory, plus owner for existing accounts).

**Rules-only baseline** (`leadrouter eval --demo`, runs in CI on every push):

| metric | value |
|---|---|
| tier accuracy | 90.0% |
| queue accuracy | 92.5% |
| placement accuracy (sales leads) | 100.0% |
| disqualify precision | 85.7% |
| disqualify recall | 75.0% |

The baseline's misses are exactly the intent cases:

| lead | expected | rules got | message |
|---|---|---|---|
| l28 | disqualify | A → sales | "I'd love to apply for an open AE role on your team." |
| l29 | disqualify | C → nurture | "We offer SEO services... can I get 15 minutes to pitch?" |
| l30 | A | B | "Our contract... ends in 30 days and we need 500 seats live" |
| l31 | A → review | disqualify | "I'm VP Sales at DataDune (datadune.com), writing from my personal email" |

**With Claude** (`leadrouter eval --live`, model `claude-haiku-5-5`, same 40 leads):

| metric | rules baseline | with Claude |
|---|---|---|
| tier accuracy | 90.0% | **97.5%** |
| queue accuracy | 92.5% | **97.5%** |
| placement accuracy (sales leads) | 100.0% | 100.0% |
| disqualify precision | 85.7% | **100.0%** |
| disqualify recall | 75.0% | **87.5%** |
| avg cost per lead | $0 | $0.00086 (~$0.86 per 1,000 leads) |
| avg latency per lead | ~0 ms | 5.3 s |

Claude fixed all four intent cases: the job seeker and the SEO vendor are disqualified, the urgent 500-seat buyer goes up to A, and the VP writing from Gmail goes to human review.

The one miss is safe. For l23 (`john.doe123@gmail.com`, "send me info") the expected result is disqualify. Claude scored it C with low confidence, so the guardrail sent it to `needs_review`. It went to a human, not to an AE's queue.

5 seconds per lead is fine for routing: an A-tier lead's SLA is 5 minutes.

## Configuration

`config/icp.yaml` holds the seller, target firmographics, score weights, tier thresholds, competitors, personas and the review threshold.
`config/routing.yaml` holds segments, territories, round-robin owner pools, existing accounts and SLAs.

Change a rule, run `leadrouter eval`, and see the impact before you ship.

| Env var | Default | |
|---|---|---|
| `ANTHROPIC_API_KEY` | unset | unset → demo mode |
| `LEADROUTER_DEMO` | auto | `1` forces demo, `0` forces live |
| `LEADROUTER_MODEL` | `claude-haiku-5-5` | any Claude model id |
| `LEADROUTER_PROVIDER` | `fixtures` | `http` fetches the lead's real website |
| `LEADROUTER_DB` | `decisions.db` | SQLite path |
| `SLACK_WEBHOOK_URL` | unset | the service's own Slack alerts (`/webhooks/lead`) |

## Use it from Claude (MCP)

`leadrouter mcp` is an MCP server with 6 tools (`route_lead`, `enrich_lead`, `score_lead`, `get_decision`, `list_decisions`, `routing_report`), the YAML rules as resources, and a *Triage the review queue* prompt. Add it to Claude Desktop (**Settings → Developer → Edit Config**):

```json
{
  "mcpServers": {
    "lead-router": {
      "command": "/usr/local/bin/docker",
      "args": ["compose", "-f", "/Users/YOU/inbound-lead-router/docker-compose.yml",
               "run", "--rm", "-T", "router", "leadrouter", "mcp"]
    }
  }
}
```

Then ask:
- *"What's in the lead router's review queue, and why was each one flagged?"*
- *"Why did Pieter Jansen go to sales as tier A when the rules said B?"*
- *"Show the routing report. How often did the AI override the rules, and what did it cost?"*

| Review queue, with the reasons each lead was flagged | Explaining an AI override, plus the routing report |
|---|---|
| ![Claude Desktop lists the three leads in the review queue and explains each flag](docs/images/mcp-review-queue.webp) | ![Claude Desktop explains why Pieter Jansen was upgraded from B to A and shows cost and override counts](docs/images/mcp-routing-report.webp) |

<sub>Real answers from Claude Desktop, using the MCP tools on leads that went through the n8n workflow.</sub>

It shares the decision log with the Docker router, so leads routed through n8n are there too. Setup with uv or Claude Code, the full tool list and troubleshooting: [docs/mcp.md](docs/mcp.md).

## API

| Endpoint | |
|---|---|
| `POST /route` | Route one lead and return the decision (what n8n calls) |
| `POST /webhooks/lead` | Route + run the service's own sinks (CRM file, Slack) |
| `GET /decisions?queue=needs_review` | Recent decisions |
| `GET /decisions/{lead_id}` | Full audit record for one lead |
| `GET /report` | Counts by queue, tier and owner, plus avg latency and cost |

## Project layout

```
config/            ICP + routing rules (YAML)
fixtures/          fictional companies and sample leads
evals/             40 hand-labeled leads
n8n/               importable n8n workflow
src/leadrouter/
  agent.py         Claude tool-use loop + fallback
  llm.py           Claude client and the scripted demo client
  scoring.py       deterministic ICP score
  routing.py       guardrails, segments, territories, round-robin
  providers/       enrichment: fixtures, live website (add Clearbit/Apollo/Clay here)
  sinks/           outputs: CRM file, Slack, console (add HubSpot/Salesforce here)
  store.py         SQLite decision log
  core.py          LeadRouter.route(): the one entry point
  api.py, cli.py   FastAPI + Typer
  mcp_server.py    MCP server: the same router as tools for Claude
tests/             unit, agent-loop, mocked-SDK, MCP and end-to-end tests
```

## Roadmap: how it scales

- ~~**Phase 2: MCP server.**~~ Done: `leadrouter mcp`, see [docs/mcp.md](docs/mcp.md).
- Graded ICP scoring (size bands, core vs. secondary markets, seniority) and a `calibrate` command that suggests weights and tier cutoffs from closed-won CRM history.
- Queue (Redis/SQS) between the webhook and workers. Postgres instead of SQLite.
- Real enrichment providers (Clay, Apollo) and CRM sinks (HubSpot, Salesforce) behind the existing interfaces.
- Signal-based outbound: the same pipeline, fed by intent signals instead of forms.
- Feedback loop: closed-won data recalibrates the ICP weights.

## License

MIT. All companies and people in the fixtures are fictional.
