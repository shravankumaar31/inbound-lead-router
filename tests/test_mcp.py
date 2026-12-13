"""The MCP server, tested through a real MCP client: in-process for the tools, and once over stdio as a subprocess."""

from __future__ import annotations

import asyncio
import json
import os
import sys

import pytest
from mcp import Client, StdioServerParameters

from leadrouter.config import ROOT
from leadrouter.mcp_server import build_server
from leadrouter.scoring import classify_email

SARAH = json.loads((ROOT / "fixtures" / "one_lead.json").read_text())


def _json(result) -> dict:
    assert not result.is_error, result.content[0].text
    return json.loads(result.content[0].text)


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def server(router):
    return build_server(router)


def test_lists_tools_resources_and_prompt(server):
    async def go():
        async with Client(server) as c:
            tools = {t.name: t for t in (await c.list_tools()).tools}
            resources = {str(r.uri) for r in (await c.list_resources()).resources}
            prompts = {p.name for p in (await c.list_prompts()).prompts}
            return tools, resources, prompts

    tools, resources, prompts = run(go())
    assert set(tools) == {"route_lead", "enrich_lead", "score_lead", "get_decision", "list_decisions",
                          "routing_report"}
    assert tools["route_lead"].annotations.read_only_hint is False
    assert all(tools[n].annotations.read_only_hint for n in tools if n != "route_lead")
    assert resources == {"config://icp", "config://routing"}
    assert prompts == {"triage_review_queue"}


def test_route_then_read_back(server, router):
    leads = [
        SARAH,
        {"email": "ops@unknown-startup-xyz.com", "title": "Head of Operations", "country": "US",
         "message": "We need lead routing."},
        {"email": "temp@10minutemail.com", "country": "US"},
    ]

    async def go():
        async with Client(server) as c:
            routed = [_json(await c.call_tool("route_lead", lead)) for lead in leads]
            one = _json(await c.call_tool("get_decision", {"lead_id": routed[0]["lead_id"]}))
            review = _json(await c.call_tool("list_decisions", {"queue": "needs_review"}))
            everything = _json(await c.call_tool("list_decisions", {}))
            report = _json(await c.call_tool("routing_report", {}))
            missing = await c.call_tool("get_decision", {"lead_id": "lead_nope"})
            return routed, one, review, everything, report, missing

    routed, one, review, everything, report, missing = run(go())
    sarah, unknown, temp = routed
    assert (sarah["tier"], sarah["queue"], sarah["segment"], sarah["territory"]) == ("A", "sales", "mid_market", "NA")
    assert sarah["owner"] and sarah["company"] == "Northwind Analytics" and sarah["model"] == "fake-rules-agent"
    assert unknown["queue"] == "needs_review" and temp["queue"] == "disqualified"

    assert one["lead"]["email"] == SARAH["email"] and one["lead"]["source"] == "mcp"
    assert [d["email"] for d in review["decisions"]] == [unknown["email"]]
    assert everything["count"] == 3
    assert report["leads"] == 3 and report["by_queue"] == {"sales": 1, "needs_review": 1, "disqualified": 1}
    demo = report["by_model"]["fake-rules-agent"]
    assert demo["leads"] == 3 and demo["total_cost_usd"] == 0 and demo["avg_latency_ms"] is not None
    assert report["server_mode"].startswith("demo")
    assert sarah["llm_calls"] == 0  # the scripted demo agent makes no model calls
    assert missing.is_error and "list_decisions" in missing.content[0].text
    assert not router.settings.crm_out_path.exists()  # notify defaults to False: no CRM file, no Slack


def test_enrich_and_score_are_rules_only(server, router, monkeypatch):
    def no_llm(*args, **kwargs):
        raise AssertionError("enrich_lead and score_lead must not call the model")

    monkeypatch.setattr(router.llm, "create", no_llm)

    async def go():
        async with Client(server) as c:
            enriched = _json(await c.call_tool("enrich_lead", {"email": "felix.wagner.de@gmail.com",
                                                                "domain": "datadune.com"}))
            scored = _json(await c.call_tool("score_lead", {"email": SARAH["email"], "title": SARAH["title"],
                                                             "country": "US"}))
            return enriched, scored

    enriched, scored = run(go())
    assert enriched["email_type"] == classify_email("felix.wagner.de@gmail.com", router.icp.competitors) == "free"
    assert enriched["company"]["name"] == "DataDune"
    assert scored["rule_tier"] == "A" and scored["total"] == sum(scored["components"].values())
    assert scored["tier_cutoffs"] == router.icp.tiers
    assert router.store.report()["leads"] == 0  # nothing saved


def test_resources_and_prompt(server):
    async def go():
        async with Client(server) as c:
            icp = await c.read_resource("config://icp")
            prompt = await c.get_prompt("triage_review_queue")
            return icp, prompt

    icp, prompt = run(go())
    assert icp.contents[0].text == (ROOT / "config" / "icp.yaml").read_text()
    assert "needs_review" in prompt.messages[0].content.text


def test_stdio_subprocess(tmp_path):
    """Launch `leadrouter mcp` like Claude Desktop does: stdout must carry only the protocol."""
    env = {**os.environ, "LEADROUTER_DB": str(tmp_path / "d.db"), "LEADROUTER_CRM_OUT": str(tmp_path / "c.jsonl")}
    env.pop("SLACK_WEBHOOK_URL", None)
    params = StdioServerParameters(command=sys.executable, args=["-m", "leadrouter.cli", "mcp", "--demo"], env=env)

    async def go():
        async with Client(params, read_timeout_seconds=30) as c:
            names = {t.name for t in (await c.list_tools()).tools}
            routed = _json(await c.call_tool("route_lead", SARAH))
            return names, routed

    names, routed = run(go())
    assert "route_lead" in names and routed["queue"] == "sales"
