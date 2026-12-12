from __future__ import annotations

from rich.console import Console

from ..models import RoutingResult

COLORS = {"sales": "green", "needs_review": "yellow", "nurture": "cyan", "disqualified": "red"}


class ConsoleSink:
    name = "console"

    def __init__(self, console: Console | None = None):
        self.console = console or Console(stderr=True)

    def send(self, result: RoutingResult) -> None:
        r, q = result.route, result.qualification
        color = COLORS.get(r.queue, "white")
        self.console.print(f"[{color}]{r.queue:<13}[/] {result.lead.email:<38} tier={q.tier:<10} "
                           f"owner={r.owner or '-'}")
