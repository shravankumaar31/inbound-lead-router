from leadrouter.models import Enrichment, Lead, Qualification, Score
from leadrouter.routing import route, segment_for, territory_for
from leadrouter.store import DecisionStore


def qual(tier, rule_tier=None, confidence=0.9, source="agent", hard=False):
    score = Score(total=90, components={}, rule_tier=rule_tier or tier, hard_disqualify=hard,
                  disqualify_reason="disposable email" if hard else None)
    return Qualification(tier=tier, persona="champion", confidence=confidence, reasons=["r"], score=score,
                         source=source)


def test_segments_and_territories(routing_cfg):
    assert segment_for(5000, routing_cfg) == "enterprise"
    assert segment_for(200, routing_cfg) == "mid_market"
    assert segment_for(None, routing_cfg) == "smb"
    assert territory_for("no", routing_cfg) == "EMEA"
    assert territory_for("BR", routing_cfg) == "ROW"


def test_round_robin_alternates(icp, routing_cfg, provider):
    store = DecisionStore(":memory:")
    enr = Enrichment(company=provider.lookup_company("northwindanalytics.com"))
    lead = Lead(email="a@northwindanalytics.com")
    owners = [route(lead, enr, qual("A"), icp, routing_cfg, store).owner for _ in range(3)]
    assert owners == ["elena.rossi", "femi.adeyemi", "elena.rossi"]


def test_existing_account_goes_to_owner(icp, routing_cfg, provider):
    enr = Enrichment(company=provider.lookup_company("pinecrest-saas.com"))
    r = route(Lead(email="o@pinecrest-saas.com"), enr, qual("A"), icp, routing_cfg, DecisionStore(":memory:"))
    assert (r.queue, r.owner) == ("sales", "maya.chen")


def test_hard_disqualify_beats_the_agent(icp, routing_cfg):
    r = route(Lead(email="x@mailinator.com"), Enrichment(), qual("A", rule_tier="disqualify", hard=True), icp,
              routing_cfg, DecisionStore(":memory:"))
    assert r.queue == "disqualified"


def test_big_upgrade_goes_to_review(icp, routing_cfg, provider):
    enr = Enrichment(company=provider.lookup_company("harborhealth.org"))
    r = route(Lead(email="n@harborhealth.org"), enr, qual("A", rule_tier="C"), icp, routing_cfg,
              DecisionStore(":memory:"))
    assert r.queue == "needs_review" and "upgraded C to A" in r.reasons[0]


def test_one_tier_upgrade_is_trusted(icp, routing_cfg, provider):
    enr = Enrichment(company=provider.lookup_company("ferrovia-logistics.com"))
    r = route(Lead(email="p@ferrovia-logistics.com"), enr, qual("A", rule_tier="B"), icp, routing_cfg,
              DecisionStore(":memory:"))
    assert r.queue == "sales" and r.sla_minutes == 5


def test_domain_mismatch_and_low_confidence_go_to_review(icp, routing_cfg, provider):
    enr = Enrichment(company=provider.lookup_company("datadune.com"))
    r = route(Lead(email="felix@gmail.com"), enr, qual("A"), icp, routing_cfg, DecisionStore(":memory:"))
    assert r.queue == "needs_review" and "does not match" in r.reasons[0]
    r2 = route(Lead(email="x@datadune.com"), enr, qual("A", confidence=0.4), icp, routing_cfg,
               DecisionStore(":memory:"))
    assert r2.queue == "needs_review"


def test_tier_c_goes_to_nurture(icp, routing_cfg, provider):
    enr = Enrichment(company=provider.lookup_company("tinyleaf.co"))
    r = route(Lead(email="c@tinyleaf.co"), enr, qual("C"), icp, routing_cfg, DecisionStore(":memory:"))
    assert (r.queue, r.owner) == ("nurture", "marketing-nurture")
