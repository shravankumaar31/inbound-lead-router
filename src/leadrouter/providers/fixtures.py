"""Offline provider backed by fixtures/companies.json. Used for demo mode, tests and evals."""

from __future__ import annotations

import json
from pathlib import Path

from ..models import Company


class FixtureProvider:
    def __init__(self, path: Path):
        raw = json.loads(path.read_text())
        self._companies = {d.lower(): Company.model_validate(c) for d, c in raw.items()}

    def lookup_company(self, domain: str) -> Company | None:
        return self._companies.get(domain.strip().lower())

    def website_summary(self, domain: str) -> str | None:
        company = self.lookup_company(domain)
        return company.description if company else None

    def tech_stack(self, domain: str) -> list[str]:
        company = self.lookup_company(domain)
        return list(company.tech) if company else []
