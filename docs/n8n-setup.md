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

### Slack (free workspace)

1. In Slack, create two public channels: `#sales-alerts` and `#revops-review`.
2. At https://api.slack.com/apps, click **Create New App**, then either:
   - **Paste a manifest** with the JSON below, or
   - create it from scratch, then under **OAuth & Permissions → Bot Token Scopes** add `chat:write` and
     `chat:write.public`. The second scope lets the bot post without being invited to each channel.
3. Click **Install to *your workspace*** → **Allow**, then copy the **Bot User OAuth Token** (`xoxb-...`).
4. In n8n, open **Slack: Alert Owner** → **Credential to connect with** → **Create new credential** → paste the token
   as the **Access Token**. Select the same credential in **Slack: Review Queue**. Save the workflow.

```json
{
  "display_information": { "name": "Lead Router" },
  "features": { "bot_user": { "display_name": "Lead Router", "always_online": false } },
  "oauth_config": { "scopes": { "bot": ["chat:write", "chat:write.public"] } },
  "settings": { "org_deploy_enabled": false, "socket_mode_enabled": false, "token_rotation_enabled": false }
}
```

Test: a tier A lead posts "Tier A lead for *owner* (SLA 5 min)" in `#sales-alerts`; the unknown-startup lead posts
"Lead needs review" in `#revops-review`. Run the same lead twice and the owner alternates (round-robin).

You can test without credentials: run the workflow and watch the Switch pick a branch. The Slack and HubSpot nodes will error, which is expected.

### HubSpot (free CRM)

New HubSpot accounts no longer offer private apps; they use **service keys** instead.

1. In HubSpot: **⚙ Settings → Development → Legacy Apps**. If it says legacy apps aren't available on this account,
   click **Create a service key**. Older accounts can create a private app there instead; the token works the same.
2. Name it `Lead Router` and add the scopes `crm.objects.contacts.read` and `crm.objects.contacts.write`.
3. Create it and copy the key.
4. In n8n, open **HubSpot: Upsert Contact** → **Credential to connect with** → **Create new credential**. Under
   **Connect using**, pick **APP Token** (called **Service Key** in newer n8n), **not API Key**: HubSpot switched
   off API keys in 2022. Paste the key and save. It should say "Connection tested successfully".

Test: send the sample lead, then check **CRM → Contacts** for Sarah Lee, VP Revenue Operations, associated with
Northwind Analytics.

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
