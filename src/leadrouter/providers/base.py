"""The enrichment interface. Add Clearbit, Apollo, Clay or your warehouse by implementing these three methods."""

from __future__ import annotations

from typing import Protocol

from ..models import Company


class EnrichmentProvider(Protocol):
    def lookup_company(self, domain: str) -> Company | None: ...

    def website_summary(self, domain: str) -> str | None: ...

    def tech_stack(self, domain: str) -> list[str]: ...
