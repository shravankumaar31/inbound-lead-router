"""Deterministic ICP scoring. Pure functions, no I/O: easy to test and to explain to RevOps."""

from __future__ import annotations

import re

from .config import IcpConfig
from .models import Company, EmailType, Lead, Score

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+'-]+@([A-Za-z0-9-]+\.)+[A-Za-z]{2,}$")

FREE_DOMAINS = {
    "gmail.com", "googlemail.com", "yahoo.com", "outlook.com", "hotmail.com", "live.com", "icloud.com",
    "me.com", "aol.com", "proton.me", "protonmail.com", "gmx.com", "gmx.de", "yandex.com", "mail.com",
    "zoho.com", "qq.com", "163.com", "rediffmail.com",
}
DISPOSABLE_DOMAINS = {
    "mailinator.com", "10minutemail.com", "guerrillamail.com", "tempmail.com", "temp-mail.org",
    "trashmail.com", "yopmail.com", "sharklasers.com", "getnada.com", "dispostable.com",
}


def classify_email(email: str, competitors: list[str]) -> EmailType:
    email = email.strip().lower()
    if not EMAIL_RE.match(email):
        return "invalid"
    domain = email.rsplit("@", 1)[1]
    if domain in {c.lower() for c in competitors}:
        return "competitor"
    if domain in DISPOSABLE_DOMAINS:
        return "disposable"
    if domain in FREE_DOMAINS:
        return "free"
    return "work"


def persona_for(title: str, icp: IcpConfig) -> str:
    words = f" {re.sub(r'[^a-z0-9-]+', ' ', title.lower())} "
    for persona, keywords in icp.personas.items():
        if any(f" {k} " in words for k in keywords):
            return persona
    return "unknown"


def _employee_points(employees: int | None, icp: IcpConfig) -> float:
    if employees is None:
        return 0.0
    lo, hi = icp.target.employees["min"], icp.target.employees["max"]
    weight = icp.weights["employees"]
    if lo <= employees <= hi:
        return weight
    if lo / 2 <= employees < lo or hi < employees <= hi * 2:
        return weight / 2
    return 0.0


def score_lead(lead: Lead, email_type: EmailType, company: Company | None, tech: list[str],
               icp: IcpConfig) -> Score:
    w, t = icp.weights, icp.target
    persona = persona_for(lead.title, icp)

    hard = {"invalid": "invalid email", "disposable": "disposable email", "competitor": "competitor domain"}
    if email_type in hard:
        return Score(total=0, components={}, rule_tier="disqualify", disqualify_reason=hard[email_type],
                     hard_disqualify=True, persona=persona, reasons=[hard[email_type]])
    if email_type == "free" and company is None:
        return Score(total=0, components={}, rule_tier="disqualify",
                     disqualify_reason="personal email and no company found", persona=persona,
                     reasons=["personal email and no company found"])

    country = (company.country if company and company.country else lead.country).upper()
    all_tech = {x.lower() for x in (company.tech if company else [])} | {x.lower() for x in tech}
    matched = [s for s in t.tech_signals if s.lower() in all_tech]
    industry_ok = bool(company and company.industry.lower() in {i.lower() for i in t.industries})

    components = {
        "employees": _employee_points(company.employees if company else None, icp),
        "industry": w["industry"] if industry_ok else 0.0,
        "geo": w["geo"] if country in t.countries else 0.0,
        "tech": w["tech"] * min(len(matched), 2) / 2,
        "email": w["email"] if email_type == "work" else 0.0,
    }
    total = round(sum(components.values()))
    rule_tier = "A" if total >= icp.tiers["A"] else "B" if total >= icp.tiers["B"] else "C"

    reasons = []
    if company:
        reasons.append(f"{company.name}: {company.industry or 'unknown industry'}, "
                       f"{company.employees if company.employees is not None else '?'} employees, {country or '?'}")
    else:
        reasons.append("company not found")
    if matched:
        reasons.append("tech signals: " + ", ".join(matched))
    reasons.append(f"ICP score {total}/100")
    return Score(total=total, components=components, rule_tier=rule_tier, persona=persona, reasons=reasons)
