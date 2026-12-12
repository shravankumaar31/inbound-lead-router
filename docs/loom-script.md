# 3-minute demo script

1. **The problem (20s).** "Inbound leads wait hours for triage, and rules-only routers send job seekers to AEs."
2. **Run it (40s).** `uv run leadrouter run fixtures/leads.json`. Point at the table: tier, score, owner, SLA,
   and the existing customer going to their account owner.
3. **The baseline gap (40s).** `uv run leadrouter eval --demo`. Show the 4 misses: a job seeker routed to sales, an
   SEO vendor in nurture, an urgent 500-seat buyer under-tiered, a VP on Gmail thrown away.
4. **The agent (40s).** `uv run leadrouter eval --live`. Show the misses fixed, cost per lead, latency.
   Open `routing.py`: guardrails in code, the review queue for big upgrades and identity mismatches.
5. **n8n (30s).** Show the workflow, send the curl, and watch the Switch branch to Slack and HubSpot.
6. **Close (10s).** "Rules in YAML, intent from Claude, guardrails in code, measured by evals. Next: an MCP server."
