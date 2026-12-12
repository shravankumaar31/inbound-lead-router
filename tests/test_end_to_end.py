import json

from leadrouter.config import ROOT
from leadrouter.evaluation import run_eval
from leadrouter.models import Lead
from leadrouter.sinks.slack import format_message


def test_demo_leads_route_and_persist(router):
    leads = [Lead.model_validate(x) for x in json.loads((ROOT / "fixtures" / "leads.json").read_text())]
    results = [router.route(lead, notify=True) for lead in leads]
    assert {r.route.queue for r in results} == {"sales", "nurture", "disqualified", "needs_review"}
    assert router.store.report()["leads"] == len(leads)
    crm_lines = router.settings.crm_out_path.read_text().splitlines()
    assert len(crm_lines) == sum(r.route.queue != "disqualified" for r in results)
    assert "Tier A lead" in format_message(results[0])


def test_eval_baseline_holds(settings):
    """Guards the rules baseline. The four misses are intent cases only a real model can catch."""
    report = run_eval(ROOT / "evals" / "labeled_leads.json", settings=settings)
    assert report.n == 40
    assert report.tier_hits >= 36 and report.placement_hits == report.placement_n
    assert {m["id"] for m in report.misses} == {"l28", "l29", "l30", "l31"}
