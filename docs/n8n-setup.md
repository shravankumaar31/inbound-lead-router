# n8n setup

The n8n workflow owns the trigger and the integrations. The Python service owns the decision.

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

The response is the full routing decision. Activate the workflow to use the production URL `/webhook/inbound-lead`.

## Running n8n outside Docker

Point the **Route Lead** node's URL at wherever the router runs, e.g. `http://localhost:8000/route`.
