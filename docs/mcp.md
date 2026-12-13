# Use the router from Claude (MCP)

[MCP](https://modelcontextprotocol.io) lets an AI assistant call your code as tools. `leadrouter mcp` starts an MCP
server over stdio, so Claude Desktop, Claude Code or any MCP client can route leads, read the decision log and
explain routing in plain English. It runs the same `LeadRouter.route()` as the API and the n8n workflow, so the
answers always match what n8n did.

## Tools

| Tool | What it does | Calls Claude? | Saves anything? |
|---|---|---|---|
| `route_lead` | Full pipeline: enrich, AI qualification, guardrails, owner, SLA | yes, in live mode (~$0.001) | the decision. With `notify=true` it also posts to the Slack webhook and CRM file |
| `enrich_lead` | Email type, company firmographics, tech stack | no | no |
| `score_lead` | Rules-only ICP score with the points per factor, weights and tier cutoffs | no | no |
| `get_decision` | Full audit record for one lead | no | no |
| `list_decisions` | Recent decisions, optionally for one queue (`needs_review`, `sales`, …) | no | no |
| `routing_report` | Leads by queue, tier and owner; latency; AI cost; how often the AI overrode the rules; the same split per model (`fake-rules-agent` rows are from demo mode) | no | no |

**Resources:** `config://icp` and `config://routing` (the YAML rules), so Claude can explain *why* a lead scored
as it did.
**Prompt:** `triage_review_queue` walks through the leads waiting on a human and suggests a tier for each. It
never re-routes anything.

`notify` is off by default, so trying out a lead from Claude doesn't ping your sales team.

## Connect Claude Desktop

Open Claude Desktop → **Settings → Developer → Edit Config**. That opens `claude_desktop_config.json`. Add one of
the two entries below, save, then quit and reopen Claude Desktop.

Claude Desktop doesn't expand `~`, so use full paths. Replace `/Users/YOU` with your home folder (`echo $HOME`).

### Option A: Docker (no Python setup)

Run `docker compose build` once in the repo first. Then:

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

- It shares the `/data` volume with the running router, so **leads routed through n8n show up** when you ask
  Claude about the review queue or the report.
- It reads the repo's `.env`, so it runs in live mode when `ANTHROPIC_API_KEY` is set there, and in demo mode
  otherwise.
- `-T` matters: MCP talks over stdin and stdout, and a TTY would corrupt the messages.
- If `/usr/local/bin/docker` doesn't exist, use the path `which docker` prints.

### Option B: uv

```json
{
  "mcpServers": {
    "lead-router": {
      "command": "/Users/YOU/.local/bin/uv",
      "args": ["run", "--directory", "/Users/YOU/inbound-lead-router", "leadrouter", "mcp"],
      "env": {"LEADROUTER_DB": "/Users/YOU/inbound-lead-router/decisions.db"}
    }
  }
}
```

It starts faster but uses its own decision log, separate from the Docker router's. Add
`"ANTHROPIC_API_KEY": "..."` to `env` for live mode. That file lives on your machine only; never commit it.

## Connect Claude Code

```bash
claude mcp add lead-router -- docker compose -f "$HOME/inbound-lead-router/docker-compose.yml" run --rm -T router leadrouter mcp
```

## Things to ask

| Ask | Claude uses |
|---|---|
| "What's in the lead router's review queue, and why was each one flagged?" | `list_decisions`, `get_decision` |
| "Route this lead: Dana Wright, RevOps Manager at signalpeak.io, Canada. 'Our round-robin is a spreadsheet. Help.'" | `route_lead` |
| "Why did Pieter Jansen go to sales as tier A when the rules said B?" | `list_decisions`, `get_decision` |
| "If a VP Sales from kestrelpay.com filled in the form, what would the rules score be?" | `score_lead` |
| "Show the routing report. How much has the AI cost so far, and how often did it override the rules?" | `routing_report` |
| "Which ICP factor carries the most weight? Read the config." | `config://icp` |

Or pick the **Triage the review queue** prompt from the attachment menu (the **+** button) in Claude Desktop.

Claude Desktop asks before each tool call. Allow it once, or always for the read-only tools.

## Troubleshooting

- **The server doesn't show up, or shows as failed:** open Settings → Developer, pick `lead-router` and check
  the log. Logs are also in `~/Library/Logs/Claude/mcp-server-lead-router.log`.
- **Docker: "no such service" or "image not found":** run `docker compose build` in the repo folder, and check
  that the `-f` path is right.
- **Tools work but every answer says `fake-rules-agent`:** that's demo mode. Put `ANTHROPIC_API_KEY` in `.env`
  (Docker) or in the `env` block (uv).
- **Test it without Claude:** `npx @modelcontextprotocol/inspector uv run leadrouter mcp` opens a browser UI that
  lists and calls the tools.
