# n8n setup

The n8n workflow owns the trigger and the integrations. The Python service owns the decision.

**Cost:** self-hosted n8n (the Community Edition) is free. Everything here, including the Webhook, HTTP Request,
Switch, Slack and HubSpot nodes, works without a paid plan. A free Slack workspace and the free HubSpot CRM are
enough for the optional integrations.

```
Webhook ─▶ Route Lead (POST /route) ─┬─▶ Respond with Decision
                                     └─▶ Switch on Queue ─┬─ sales        ─▶ Slack: Alert Owner ─▶ HubSpot: Upsert Contact
                                                          ├─ needs_review ─▶ Slack: Review Queue
                                                          ├─ nurture      ─▶ HubSpot: Upsert Contact
                                                          └─ disqualified ─▶ Log only
```

## 1. Start the stack

```bash
docker compose up --build
```

- Router: http://localhost:8000/docs
- n8n: http://localhost:5678 (create the owner account on first run)

## 2. Import the workflow

Either drag `n8n/inbound-lead-router.json` into the n8n editor, or run:

```bash
docker compose exec n8n n8n import:workflow --input=/workflows/inbound-lead-router.json
```

## 3. Connect credentials (optional)

The workflow ships without credentials. Open each node and pick or create one:

| Node | Credential | Notes |
|---|---|---|
| Slack: Alert Owner / Review Queue | Slack API | Change the channel names (`#sales-alerts`, `#revops-review`) to yours |
| HubSpot: Upsert Contact | HubSpot App Token | A private app with `crm.objects.contacts.write` |

You can test without credentials: run the workflow and watch the Switch pick a branch. The Slack and HubSpot nodes will error, which is expected.

## 4. Send a test lead

Click **Execute workflow** (test mode), then:

```bash
curl -X POST http://localhost:5678/webhook-test/inbound-lead \
  -H 'content-type: application/json' \
  -d @fixtures/one_lead.json
```

n8n shows "Waiting for trigger event" until this request arrives. That's normal: it listens for exactly one
request, so click **Execute workflow** again before each test lead.

The response is the full routing decision. Without Slack/HubSpot credentials, the run stops at the first Slack or
HubSpot node with "Node does not have any credentials set" and is marked as an error. The routing itself
succeeded; check the Switch output. Activate the workflow to use the production URL `/webhook/inbound-lead`.

## Running n8n without Docker

Needs Node.js 24 or newer (`node --version`).

```bash
# terminal 1: the router
uv run leadrouter serve            # http://localhost:8000

# terminal 2: n8n
npx n8n                            # http://localhost:5678
```

Import the workflow as in step 2 (drag the file into the editor), then open the **Route Lead (AI agent)** node and
change its URL from `http://router:8000/route` to `http://localhost:8000/route`. The `router` hostname only exists
inside docker compose.
