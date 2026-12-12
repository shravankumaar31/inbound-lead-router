"""Runs the real AnthropicLLM + agent loop against the real SDK, with HTTP mocked at the transport layer."""

import json

import anthropic
import httpx2

from leadrouter.agent import QualificationAgent
from leadrouter.llm import AnthropicLLM
from leadrouter.models import Lead


def message(content, stop_reason, i):
    return {"id": f"msg_{i}", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
            "content": content, "stop_reason": stop_reason, "stop_sequence": None,
            "usage": {"input_tokens": 1200, "output_tokens": 80}}


def test_agent_against_sdk_with_mocked_http(icp, provider):
    sent = []
    replies = [
        message([{"type": "text", "text": "Checking the company."},
                 {"type": "tool_use", "id": "toolu_1", "name": "lookup_company",
                  "input": {"domain": "ferrovia-logistics.com"}}], "tool_use", 1),
        message([{"type": "tool_use", "id": "toolu_2", "name": "score_against_icp", "input": {}}], "tool_use", 2),
        message([{"type": "tool_use", "id": "toolu_3", "name": "submit_qualification",
                  "input": {"tier": "A", "persona": "economic_buyer", "confidence": 0.85,
                            "reasons": ["B fit", "contract ends in 30 days, 500 seats"]}}], "tool_use", 3),
    ]

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(json.loads(request.content))
        return httpx2.Response(200, json=replies[len(sent) - 1])

    client = anthropic.Anthropic(api_key="test-key", http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
                                 max_retries=0)
    llm = AnthropicLLM("claude-haiku-5-5", client=client)
    lead = Lead(email="pieter@ferrovia-logistics.com", title="VP Sales",
                message="Contract ends in 30 days, need 500 seats live")
    enr, q, usage = QualificationAgent(llm, provider, icp).run(lead)

    assert (q.tier, q.score.rule_tier, q.source) == ("A", "B", "agent")
    assert enr.company and enr.company.name == "Ferrovia Logistics"
    assert usage.llm_calls == 3 and usage.input_tokens == 3600
    assert usage.cost_usd == round((3600 * 0.10 + 240 * 0.50) / 1e6, 6)

    first = sent[0]
    assert first["model"] == "claude-haiku-5-5" and "max_tokens" in first
    submit = next(t for t in first["tools"] if t["name"] == "submit_qualification")
    assert submit["strict"] is True
    # Second request echoes the assistant turn unchanged, then the tool result.
    assert sent[1]["messages"][1]["content"][1]["type"] == "tool_use"
    tool_result = sent[1]["messages"][2]["content"][0]
    assert tool_result["tool_use_id"] == "toolu_1"
    assert json.loads(tool_result["content"])["company"]["employees"] == 900
