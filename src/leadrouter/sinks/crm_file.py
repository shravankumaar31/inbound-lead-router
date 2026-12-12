"""Stand-in for a CRM upsert: appends one JSON line per lead, shaped like a contact + owner assignment."""

from __future__ import annotations

import json
from pathlib import Path

from ..models import RoutingResult


class JsonlCrmSink:
    name = "crm_file"

    def __init__(self, path: Path):
        self.path = path

    def send(self, result: RoutingResult) -> None:
        if result.route.queue == "disqualified":
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lead, q, r = result.lead, result.qualification, result.route
        record = {
            "email": lead.email,
            "firstname": lead.first_name,
            "lastname": lead.last_name,
            "jobtitle": lead.title,
            "company": result.enrichment.company.name if result.enrichment.company else lead.company,
            "lead_tier": q.tier,
            "icp_score": q.score.total,
            "persona": q.persona,
            "owner": r.owner,
            "lifecycle_queue": r.queue,
            "sla_minutes": r.sla_minutes,
            "routing_reasons": "; ".join(r.reasons),
        }
        with self.path.open("a") as f:
            f.write(json.dumps(record) + "\n")
