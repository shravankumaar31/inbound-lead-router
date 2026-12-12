import json

from fastapi.testclient import TestClient

from leadrouter import api
from leadrouter.config import ROOT


def test_route_webhook_and_decisions(settings, monkeypatch, tmp_path):
    monkeypatch.setenv("LEADROUTER_DEMO", "1")
    monkeypatch.setenv("LEADROUTER_DB", str(tmp_path / "d.db"))
    monkeypatch.setenv("LEADROUTER_CRM_OUT", str(tmp_path / "crm.jsonl"))
    monkeypatch.delenv("SLACK_WEBHOOK_URL", raising=False)
    lead = json.loads((ROOT / "fixtures" / "one_lead.json").read_text())

    with TestClient(api.app) as client:
        assert client.get("/health").json()["demo"] is True

        r = client.post("/route", json=lead)
        assert r.status_code == 200
        body = r.json()
        assert body["route"]["queue"] == "sales" and body["qualification"]["tier"] == "A"
        assert not (tmp_path / "crm.jsonl").exists()  # /route never runs sinks

        hook = client.post("/webhooks/lead", json={**lead, "id": "lead_hook"}).json()
        assert hook["lead"]["id"] == "lead_hook"
        assert (tmp_path / "crm.jsonl").read_text().count("\n") == 1

        assert client.get("/decisions/lead_hook").json()["route"]["queue"] == "sales"
        assert len(client.get("/decisions", params={"queue": "sales"}).json()) == 2
        assert client.get("/decisions/nope").status_code == 404
        assert client.get("/report").json()["leads"] == 2
        assert client.post("/route", json={"first_name": "no email"}).status_code == 422
