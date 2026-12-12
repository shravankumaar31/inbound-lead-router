"""Posts A/B leads and review items to a Slack incoming webhook."""

from __future__ import annotations

import logging

import httpx

from ..models import RoutingResult

log = logging.getLogger(__name__)


def format_message(result: RoutingResult) -> str:
    lead, q, r = result.lead, result.qualification, result.route
    company = result.enrichment.company.name if result.enrichment.company else (lead.company or lead.domain)
    head = {"sales": f":rotating_light: *Tier {q.tier} lead* for *{r.owner}* (SLA {r.sla_minutes} min)",
            "needs_review": ":mag: *Lead needs review*"}.get(r.queue, f"Lead routed to {r.queue}")
    lines = [
        head,
        f"*{lead.first_name} {lead.last_name}*, {lead.title or 'no title'} at *{company}* ({lead.email})",
        f"ICP score {q.score.total}/100 · {r.segment} · {r.territory} · confidence {q.confidence:.2f}",
        "• " + "\n• ".join(q.reasons[:4] + r.reasons[:2]),
    ]
    if lead.message:
        lines.append(f"> {lead.message[:300]}")
    return "\n".join(lines)


class SlackSink:
    name = "slack"

    def __init__(self, webhook_url: str, queues: tuple[str, ...] = ("sales", "needs_review")):
        self.url = webhook_url
        self.queues = queues

    def send(self, result: RoutingResult) -> None:
        if result.route.queue not in self.queues:
            return
        try:
            httpx.post(self.url, json={"text": format_message(result)}, timeout=5).raise_for_status()
        except httpx.HTTPError as exc:
            log.warning("Slack post failed for %s: %s", result.lead.id, exc)
