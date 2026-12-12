"""Data shapes that flow through the pipeline. Everything the API returns is one of these."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

Tier = Literal["A", "B", "C", "disqualify"]
Queue = Literal["sales", "needs_review", "nurture", "disqualified"]
EmailType = Literal["work", "free", "disposable", "competitor", "invalid"]

TIER_RANK: dict[str, int] = {"A": 0, "B": 1, "C": 2, "disqualify": 3}


class Lead(BaseModel):
    """An inbound form submission. Every field is untrusted user input."""

    id: str = Field(default_factory=lambda: f"lead_{uuid.uuid4().hex[:12]}")
    email: str
    first_name: str = ""
    last_name: str = ""
    title: str = ""
    company: str = ""
    country: str = ""  # ISO 3166-1 alpha-2, e.g. "US"
    message: str = Field(default="", max_length=4000)
    source: str = "web_form"

    @property
    def domain(self) -> str:
        return self.email.rsplit("@", 1)[-1].strip().lower() if "@" in self.email else ""


class Company(BaseModel):
    domain: str
    name: str
    industry: str = ""
    employees: int | None = None
    country: str = ""
    tech: list[str] = Field(default_factory=list)
    description: str = ""


class Enrichment(BaseModel):
    email_type: EmailType | None = None
    company: Company | None = None
    website_summary: str | None = None
    tech: list[str] = Field(default_factory=list)
    tool_calls: list[str] = Field(default_factory=list)


class Score(BaseModel):
    """Deterministic ICP fit score computed from config/icp.yaml."""

    total: int
    components: dict[str, float]
    rule_tier: Tier
    disqualify_reason: str | None = None
    hard_disqualify: bool = False  # invalid / disposable / competitor: no model can override
    persona: str = "unknown"
    reasons: list[str] = Field(default_factory=list)


class Qualification(BaseModel):
    tier: Tier
    persona: str
    confidence: float = Field(ge=0, le=1)
    reasons: list[str]
    score: Score
    source: Literal["agent", "rules_fallback"]


class Route(BaseModel):
    queue: Queue
    owner: str | None
    segment: str
    territory: str
    sla_minutes: int | None
    reasons: list[str]


class Usage(BaseModel):
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    llm_calls: int = 0


class RoutingResult(BaseModel):
    lead: Lead
    enrichment: Enrichment
    qualification: Qualification
    route: Route
    usage: Usage
    latency_ms: int
    created_at: str
