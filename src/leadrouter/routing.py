"""Routing: turn a qualification into a queue, an owner and an SLA, using config/routing.yaml.

The guardrails sit here rather than in the prompt, so no model output can bypass them.
"""

from __future__ import annotations

from typing import Protocol

from .config import IcpConfig, RoutingConfig
from .models import TIER_RANK, Enrichment, Lead, Qualification, Route


class RoundRobin(Protocol):
    def next_index(self, pool: str, size: int) -> int: ...


def segment_for(employees: int | None, cfg: RoutingConfig) -> str:
    n = employees or 0
    return next(s.name for s in cfg.segments if n >= s.min_employees)


def territory_for(country: str, cfg: RoutingConfig) -> str:
    country = country.upper()
    return next((t for t, cs in cfg.territories.items() if country in cs), cfg.default_territory)


def review_reasons(lead: Lead, enr: Enrichment, qual: Qualification, icp: IcpConfig) -> list[str]:
    reasons = []
    if qual.source == "rules_fallback":
        reasons.append("agent failed; rules fallback needs a human check")
    if qual.confidence < icp.review_confidence_threshold:
        reasons.append(f"low confidence ({qual.confidence:.2f})")
    # Upgrades are trusted one tier at most: sending junk to an AE costs more than a slow review.
    if TIER_RANK[qual.score.rule_tier] - TIER_RANK[qual.tier] >= 2:
        reasons.append(f"agent upgraded {qual.score.rule_tier} to {qual.tier}")
    if enr.company and lead.domain and enr.company.domain.lower() != lead.domain:
        reasons.append(f"email domain {lead.domain} does not match company {enr.company.domain}")
    return reasons


def route(lead: Lead, enr: Enrichment, qual: Qualification, icp: IcpConfig, cfg: RoutingConfig,
          rr: RoundRobin) -> Route:
    company = enr.company
    segment = segment_for(company.employees if company else None, cfg)
    territory = territory_for(company.country if company and company.country else lead.country, cfg)

    def r(queue, owner, reasons, sla=None) -> Route:
        return Route(queue=queue, owner=owner, segment=segment, territory=territory, sla_minutes=sla,
                     reasons=reasons)

    if qual.score.hard_disqualify:
        return r("disqualified", None, [f"hard rule: {qual.score.disqualify_reason}"])
    if qual.tier == "disqualify":
        return r("disqualified", None, qual.reasons[:2] or ["disqualified by agent"])

    flags = review_reasons(lead, enr, qual, icp)
    if flags:
        return r("needs_review", cfg.review_owner, flags, cfg.sla_minutes.get("B"))

    if lead.domain in cfg.existing_accounts:
        return r("sales", cfg.existing_accounts[lead.domain], ["existing account: routed to account owner"],
                 cfg.sla_minutes.get(qual.tier, cfg.sla_minutes.get("B")))

    if qual.tier == "C":
        return r("nurture", cfg.nurture_owner, ["tier C: marketing nurture"])

    pools = cfg.owners.get(segment, {})
    pool_key, pool = (territory, pools[territory]) if territory in pools else ("default", pools.get("default", []))
    if not pool:
        return r("needs_review", cfg.review_owner, [f"no owner pool for {segment}/{territory}"])
    owner = pool[rr.next_index(f"{segment}/{pool_key}", len(pool))]
    return r("sales", owner, [f"tier {qual.tier}, {segment} / {territory} round-robin"],
             cfg.sla_minutes.get(qual.tier))
