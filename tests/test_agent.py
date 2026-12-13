"""Agent loop tests with scripted LLMs: the happy path, an intent-aware model, and every failure mode."""

from leadrouter.agent import QualificationAgent
from leadrouter.llm import FakeLLM, LLMTurn, ToolCall
from leadrouter.models import Lead


class ScriptedLLM:
    """Replays a fixed list of turns, the way a real model might respond."""

    model = "claude-haiku-5-5"

    def __init__(self, turns):
        self.turns = list(turns)
        self.requests = []

    def create(self, *, system, messages, tools):
        self.requests.append(list(messages))
        turn = self.turns.pop(0)
        if isinstance(turn, Exception):
            raise turn
        return turn


def tool_turn(name, args, i=0):
    block = {"type": "tool_use", "id": f"t{i}", "name": name, "input": args}
    return LLMTurn("tool_use", [ToolCall(f"t{i}", name, args)], "", [block], input_tokens=1000, output_tokens=100)


def test_fake_agent_enriches_then_submits(icp, provider):
    enr, q, usage = QualificationAgent(FakeLLM(), provider, icp).run(Lead(email="sarah@northwindanalytics.com"))
    assert enr.tool_calls == ["classify_email_type", "lookup_company", "score_against_icp"]
    assert (q.tier, q.source) == ("A", "agent")
    assert usage.llm_calls == 0 and usage.cost_usd == 0  # scripted turns are not model calls


def test_intent_aware_model_can_disqualify_a_job_seeker(icp, provider):
    llm = ScriptedLLM([
        tool_turn("lookup_company", {"domain": "vantaforge.com"}, 0),
        tool_turn("score_against_icp", {}, 1),
        tool_turn("submit_qualification", {"tier": "disqualify", "persona": "end_user", "confidence": 0.95,
                                           "reasons": ["job seeker, not a buyer"]}, 2),
    ])
    lead = Lead(email="marco@vantaforge.com", message="I'd love to apply for an AE role")
    enr, q, usage = QualificationAgent(llm, provider, icp).run(lead)
    assert q.tier == "disqualify" and q.score.rule_tier == "A"
    assert usage.input_tokens == 3000 and usage.cost_usd > 0
    # The tool results went back to the model as JSON in a user turn.
    assert llm.requests[1][-1]["content"][0]["type"] == "tool_result"


def test_api_error_falls_back_to_rules(icp, provider):
    llm = ScriptedLLM([RuntimeError("503")])
    _, q, _ = QualificationAgent(llm, provider, icp).run(Lead(email="x@northwindanalytics.com"))
    assert q.source == "rules_fallback" and q.tier == "C"  # nothing was enriched, so the score is low
    assert "LLM error" in q.reasons[-1]


def test_refusal_falls_back(icp, provider):
    llm = ScriptedLLM([LLMTurn("refusal", [], "", [])])
    _, q, _ = QualificationAgent(llm, provider, icp).run(Lead(email="x@northwindanalytics.com"))
    assert q.source == "rules_fallback"


def test_text_only_reply_gets_nudged_then_bounded(icp, provider):
    talk = LLMTurn("end_turn", [], "Thinking about it...", [{"type": "text", "text": "Thinking about it..."}])
    llm = ScriptedLLM([talk] * 8)
    _, q, usage = QualificationAgent(llm, provider, icp).run(Lead(email="x@northwindanalytics.com"))
    assert usage.llm_calls == 8 and q.source == "rules_fallback"
    assert llm.requests[1][-1] == {"role": "user", "content": "Call submit_qualification now."}


def test_invalid_submission_falls_back(icp, provider):
    llm = ScriptedLLM([tool_turn("submit_qualification", {"tier": "A", "persona": "x", "confidence": "high",
                                                          "reasons": []})])
    _, q, _ = QualificationAgent(llm, provider, icp).run(Lead(email="x@northwindanalytics.com"))
    assert q.source == "rules_fallback" and "invalid submission" in q.reasons[-1]


def test_unknown_tool_returns_error_result(icp, provider):
    llm = ScriptedLLM([
        tool_turn("delete_crm", {}, 0),
        tool_turn("submit_qualification", {"tier": "C", "persona": "unknown", "confidence": 0.5,
                                           "reasons": ["r"]}, 1),
    ])
    QualificationAgent(llm, provider, icp).run(Lead(email="x@y.com"))
    result = llm.requests[1][-1]["content"][0]
    assert result["is_error"] is True
