"""LLM clients behind one small interface.

AnthropicLLM calls Claude. FakeLLM is a scripted stand-in that follows the rules score exactly: it makes
demo mode and tests run with no API key, and it is the "rules only" baseline in the evals.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

# USD per million tokens (input, output). Used for the cost-per-lead metric.
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class LLMTurn:
    stop_reason: str
    tool_calls: list[ToolCall]
    text: str
    content: list[Any]  # raw assistant content, sent back unchanged on the next request
    input_tokens: int = 0
    output_tokens: int = 0
    meta: dict[str, Any] = field(default_factory=dict)


class LLMClient(Protocol):
    model: str

    def create(self, *, system: str, messages: list[dict], tools: list[dict]) -> LLMTurn: ...


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    pin, pout = PRICES.get(model, (0.0, 0.0))
    return (input_tokens * pin + output_tokens * pout) / 1_000_000


class AnthropicLLM:
    def __init__(self, model: str, max_tokens: int = 4096, client: Any = None):
        import anthropic

        self.model = model
        self._max_tokens = max_tokens
        self._client = client or anthropic.Anthropic()

    def create(self, *, system: str, messages: list[dict], tools: list[dict]) -> LLMTurn:
        resp = self._client.messages.create(
            model=self.model,
            max_tokens=self._max_tokens,
            system=system,
            tools=tools,
            messages=messages,
        )
        calls = [ToolCall(b.id, b.name, dict(b.input)) for b in resp.content if b.type == "tool_use"]
        text = "".join(b.text for b in resp.content if b.type == "text")
        meta = {}
        if resp.stop_reason == "refusal" and getattr(resp, "stop_details", None):
            meta["refusal_category"] = resp.stop_details.category
        return LLMTurn(resp.stop_reason or "", calls, text, list(resp.content),
                       resp.usage.input_tokens, resp.usage.output_tokens, meta)


_LEAD_JSON = re.compile(r"```json\n(.*?)\n```", re.S)


class FakeLLM:
    """Deterministic agent: classify email, look up the company, check tech, score, then submit the rules tier.

    It never reads the lead's message, which is exactly the gap the real model closes in the evals.
    """

    model = "fake-rules-agent"
    calls_api = False  # scripted turns are not model calls: usage.llm_calls stays 0

    def create(self, *, system: str, messages: list[dict], tools: list[dict]) -> LLMTurn:
        lead = json.loads(_LEAD_JSON.search(messages[0]["content"]).group(1))
        names: dict[str, str] = {}
        results: dict[str, Any] = {}
        for m in messages:
            if not isinstance(m["content"], list):
                continue
            for b in m["content"]:
                if b.get("type") == "tool_use":
                    names[b["id"]] = b["name"]
                elif b.get("type") == "tool_result":
                    results[names[b["tool_use_id"]]] = json.loads(b["content"])

        domain = lead["email"].rsplit("@", 1)[-1].lower() if "@" in lead["email"] else ""
        step = len(results)

        def call(name: str, args: dict) -> LLMTurn:
            block = {"type": "tool_use", "id": f"fake_{step}_{name}", "name": name, "input": args}
            return LLMTurn("tool_use", [ToolCall(block["id"], name, args)], "", [block])

        if "classify_email_type" not in results:
            return call("classify_email_type", {"email": lead["email"]})
        if results["classify_email_type"]["email_type"] == "work" and "lookup_company" not in results:
            return call("lookup_company", {"domain": domain})
        company = results.get("lookup_company", {}).get("company")
        if company and not company.get("tech") and "detect_tech_stack" not in results:
            return call("detect_tech_stack", {"domain": domain})
        if "score_against_icp" not in results:
            return call("score_against_icp", {})
        s = results["score_against_icp"]
        confident = company is not None or s["rule_tier"] == "disqualify"
        return call("submit_qualification", {
            "tier": s["rule_tier"],
            "persona": s["persona"],
            "confidence": 0.9 if confident else 0.5,
            "reasons": s["reasons"],
        })
