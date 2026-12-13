"""Structural checks on the n8n export: catches broken connections and drift from the router's API."""

import json

from leadrouter.config import ROOT

WF = json.loads((ROOT / "n8n" / "inbound-lead-router.json").read_text())
NODES = {n["name"]: n for n in WF["nodes"]}


def test_every_connection_points_at_a_real_node():
    for source, outputs in WF["connections"].items():
        assert source in NODES
        for branch in outputs["main"]:
            for target in branch:
                assert target["node"] in NODES, target


def test_router_call_matches_api():
    http = NODES["Route Lead (AI agent)"]
    assert http["parameters"]["url"].endswith("/route")
    assert http["parameters"]["method"] == "POST"


def test_switch_covers_every_queue():
    from typing import get_args

    from leadrouter.models import Queue

    rules = NODES["Switch on Queue"]["parameters"]["rules"]["values"]
    queues = [r["conditions"]["conditions"][0]["rightValue"] for r in rules]
    assert sorted(queues) == sorted(get_args(Queue))
    assert len(WF["connections"]["Switch on Queue"]["main"]) == len(queues)


def test_ids_unique_and_no_credentials_shipped():
    ids = [n["id"] for n in WF["nodes"]]
    assert len(ids) == len(set(ids))
    assert all("credentials" not in n for n in WF["nodes"])


def test_node_versions_are_widely_supported():
    """Newest node versions can be missing from a user's n8n, which then drops the node's connections.

    HubSpot 2.3 did exactly that on a fresh Docker install, so pin versions that have shipped for a long time.
    """
    hubspot = next(n for n in WF["nodes"] if n["type"] == "n8n-nodes-base.hubspot")
    assert hubspot["typeVersion"] <= 2.1


def test_slack_messages_have_no_localhost_footer():
    for n in WF["nodes"]:
        if n["type"] == "n8n-nodes-base.slack":
            assert n["parameters"]["otherOptions"]["includeLinkToWorkflow"] is False
