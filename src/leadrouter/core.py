"""One entry point, `LeadRouter.route(lead)`, shared by the API, the CLI, the evals and the n8n workflow."""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime

from .agent import QualificationAgent
from .config import Settings, load_icp, load_routing
from .llm import AnthropicLLM, FakeLLM, LLMClient
from .models import Lead, RoutingResult
from .providers import EnrichmentProvider, FixtureProvider, HttpProvider
from .routing import route
from .sinks import JsonlCrmSink, Sink, SlackSink
from .store import DecisionStore

log = logging.getLogger(__name__)


class LeadRouter:
    def __init__(self, settings: Settings, *, llm: LLMClient | None = None,
                 provider: EnrichmentProvider | None = None, store: DecisionStore | None = None,
                 sinks: list[Sink] | None = None):
        self.settings = settings
        self.icp = load_icp(settings.config_dir)
        self.routing = load_routing(settings.config_dir)
        fixtures = FixtureProvider(settings.fixtures_dir / "companies.json")
        self.provider = provider or (HttpProvider(fixtures) if settings.provider == "http" else fixtures)
        self.llm = llm or (FakeLLM() if settings.demo else AnthropicLLM(settings.model))
        self.store = store or DecisionStore(settings.db_path)
        if sinks is None:
            sinks = [JsonlCrmSink(settings.crm_out_path)]
            if settings.slack_webhook_url:
                sinks.append(SlackSink(settings.slack_webhook_url))
        self.sinks = sinks
        self.agent = QualificationAgent(self.llm, self.provider, self.icp)

    def route(self, lead: Lead, *, notify: bool = False) -> RoutingResult:
        started = time.perf_counter()
        enrichment, qualification, usage = self.agent.run(lead)
        decision = route(lead, enrichment, qualification, self.icp, self.routing, self.store)
        result = RoutingResult(
            lead=lead, enrichment=enrichment, qualification=qualification, route=decision, usage=usage,
            latency_ms=round((time.perf_counter() - started) * 1000),
            created_at=datetime.now(UTC).isoformat(timespec="milliseconds"),
        )
        self.store.save(result)
        if notify:
            for sink in self.sinks:
                try:
                    sink.send(result)
                except Exception as exc:  # one broken destination must not lose the decision
                    log.warning("sink %s failed: %s", sink.name, exc)
        return result
