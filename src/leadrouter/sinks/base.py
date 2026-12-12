"""Where routed leads go. Add HubSpot or Salesforce by implementing `send`."""

from __future__ import annotations

from typing import Protocol

from ..models import RoutingResult


class Sink(Protocol):
    name: str

    def send(self, result: RoutingResult) -> None: ...
