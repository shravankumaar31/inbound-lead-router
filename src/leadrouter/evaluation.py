"""Eval harness: route every labeled lead and compare with what a RevOps human decided."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .config import Settings
from .core import LeadRouter
from .models import Lead, RoutingResult
from .store import DecisionStore


@dataclass
class EvalReport:
    model: str
    n: int = 0
    tier_hits: int = 0
    queue_hits: int = 0
    placement_hits: int = 0  # segment + territory (+ owner when labeled), for leads that reach sales
    placement_n: int = 0
    dq_tp: int = 0
    dq_fp: int = 0
    dq_fn: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    misses: list[dict] = field(default_factory=list)

    def pct(self, a: int, b: int) -> str:
        return f"{100 * a / b:.1f}%" if b else "n/a"

    def metrics(self) -> dict[str, str]:
        return {
            "model": self.model,
            "leads": str(self.n),
            "tier accuracy": self.pct(self.tier_hits, self.n),
            "queue accuracy": self.pct(self.queue_hits, self.n),
            "placement accuracy (sales leads)": self.pct(self.placement_hits, self.placement_n),
            "disqualify precision": self.pct(self.dq_tp, self.dq_tp + self.dq_fp),
            "disqualify recall": self.pct(self.dq_tp, self.dq_tp + self.dq_fn),
            "avg cost per lead": f"${self.cost_usd / max(self.n, 1):.5f}",
            "avg latency": f"{self.latency_ms // max(self.n, 1)} ms",
        }

    def to_markdown(self) -> str:
        rows = "\n".join(f"| {k} | {v} |" for k, v in self.metrics().items())
        out = f"| metric | value |\n|---|---|\n{rows}\n"
        if self.misses:
            out += "\n| lead | expected | got | why it matters |\n|---|---|---|---|\n"
            out += "\n".join(f"| {m['id']} | {m['expected']} | {m['got']} | {m['note']} |" for m in self.misses)
        return out


def _note(lead: Lead) -> str:
    return (lead.message[:70] + "...") if len(lead.message) > 70 else (lead.message or lead.email)


def run_eval(labeled_path: Path, demo: bool | None = None, settings: Settings | None = None) -> EvalReport:
    settings = settings or Settings.from_env(demo=demo)
    router = LeadRouter(settings, store=DecisionStore(":memory:"), sinks=[])
    report = EvalReport(model=router.llm.model)
    for case in json.loads(labeled_path.read_text()):
        lead, exp = Lead.model_validate(case["lead"]), case["expected"]
        res: RoutingResult = router.route(lead)
        got_tier, got_queue = res.qualification.tier, res.route.queue
        report.n += 1
        report.cost_usd += res.usage.cost_usd
        report.latency_ms += res.latency_ms
        report.tier_hits += got_tier == exp["tier"]
        report.queue_hits += got_queue == exp["queue"]
        exp_dq, got_dq = exp["queue"] == "disqualified", got_queue == "disqualified"
        report.dq_tp += exp_dq and got_dq
        report.dq_fp += got_dq and not exp_dq
        report.dq_fn += exp_dq and not got_dq
        if exp["queue"] == "sales" and got_queue == "sales":
            report.placement_n += 1
            ok = res.route.segment == exp["segment"] and res.route.territory == exp["territory"]
            if "owner" in exp:
                ok = ok and res.route.owner == exp["owner"]
            report.placement_hits += ok
        if got_tier != exp["tier"] or got_queue != exp["queue"]:
            report.misses.append({"id": lead.id, "expected": f"{exp['tier']} / {exp['queue']}",
                                  "got": f"{got_tier} / {got_queue}", "note": _note(lead)})
    router.store.close()
    return report
