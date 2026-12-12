import pytest

from leadrouter.models import Company, Lead
from leadrouter.scoring import classify_email, persona_for, score_lead


@pytest.mark.parametrize("email,expected", [
    ("a@northwindanalytics.com", "work"),
    ("someone@gmail.com", "free"),
    ("x@mailinator.com", "disposable"),
    ("anna@routewise.io", "competitor"),
    ("not-an-email", "invalid"),
    ("a@b", "invalid"),
])
def test_classify_email(email, expected, icp):
    assert classify_email(email, icp.competitors) == expected


@pytest.mark.parametrize("title,expected", [
    ("VP Revenue Operations", "economic_buyer"),
    ("Co-founder", "economic_buyer"),
    ("RevOps Manager", "champion"),
    ("SDR", "end_user"),
    ("", "unknown"),
])
def test_persona(title, expected, icp):
    assert persona_for(title, icp) == expected


def test_perfect_fit_scores_100(icp, provider):
    lead = Lead(email="x@northwindanalytics.com", country="US")
    s = score_lead(lead, "work", provider.lookup_company("northwindanalytics.com"), [], icp)
    assert s.total == 100 and s.rule_tier == "A"


def test_employee_half_credit_near_edges(icp):
    small = Company(domain="a.ai", name="A", industry="SaaS", employees=30, country="US", tech=["Stripe"])
    s = score_lead(Lead(email="k@a.ai"), "work", small, [], icp)
    assert s.components["employees"] == 15
    assert s.total == 75 and s.rule_tier == "B"


def test_unknown_company_falls_back_to_lead_country(icp):
    s = score_lead(Lead(email="x@unknown.io", country="US"), "work", None, [], icp)
    assert s.components["geo"] == icp.weights["geo"]
    assert s.rule_tier == "C"


def test_hard_and_soft_disqualify(icp):
    hard = score_lead(Lead(email="x@mailinator.com"), "disposable", None, [], icp)
    assert hard.rule_tier == "disqualify" and hard.hard_disqualify
    soft = score_lead(Lead(email="x@gmail.com"), "free", None, [], icp)
    assert soft.rule_tier == "disqualify" and not soft.hard_disqualify
