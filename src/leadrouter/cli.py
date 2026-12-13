"""Command line: `leadrouter run | serve | eval | report | mcp`."""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from .config import ROOT, Settings
from .core import LeadRouter
from .models import Lead

app = typer.Typer(add_completion=False, help="AI-agent inbound lead router.")
console = Console()

DemoOpt = typer.Option(None, "--demo/--live", help="Scripted agent (no API key) or real Claude. "
                                                   "Default: demo unless an API key is set.")


@app.command()
def run(file: Path = typer.Argument(..., help="JSON file: one lead or a list of leads."),
        demo: bool | None = DemoOpt,
        notify: bool = typer.Option(True, help="Send results to the sinks (console, CRM file, Slack)."),
        as_json: bool = typer.Option(False, "--json", help="Print full results as JSON.")):
    """Route leads from a file."""
    data = json.loads(file.read_text())
    leads = [Lead.model_validate(x) for x in (data if isinstance(data, list) else [data])]
    router = LeadRouter(Settings.from_env(demo=demo))
    results = [router.route(lead, notify=notify and not as_json) for lead in leads]
    if as_json:
        print(json.dumps([r.model_dump() for r in results], indent=2))
        return
    table = Table(title=f"Routed {len(results)} leads ({router.llm.model})")
    for col in ("lead", "tier", "score", "conf", "queue", "owner", "segment/territory", "why"):
        table.add_column(col, overflow="fold")
    for r in results:
        q, rt = r.qualification, r.route
        table.add_row(r.lead.email, q.tier, str(q.score.total), f"{q.confidence:.2f}", rt.queue, rt.owner or "-",
                      f"{rt.segment}/{rt.territory}", "; ".join(rt.reasons)[:90])
    console.print(table)
    console.print(f"Decisions saved to [bold]{router.settings.db_path}[/].")


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000, reload: bool = False):
    """Start the HTTP API (POST /route, POST /webhooks/lead)."""
    import uvicorn

    uvicorn.run("leadrouter.api:app", host=host, port=port, reload=reload)


@app.command("eval")
def eval_cmd(labeled: Path = typer.Option(ROOT / "evals" / "labeled_leads.json"),
             demo: bool | None = DemoOpt,
             out: Path | None = typer.Option(None, help="Write the results as Markdown.")):
    """Score the router against hand-labeled leads."""
    from .evaluation import run_eval

    report = run_eval(labeled, demo=demo)
    table = Table(title="Eval results")
    table.add_column("metric")
    table.add_column("value")
    for k, v in report.metrics().items():
        table.add_row(k, v)
    console.print(table)
    if report.misses:
        misses = Table(title="Misses")
        for col in ("lead", "expected", "got", "message"):
            misses.add_column(col, overflow="fold")
        for m in report.misses:
            misses.add_row(m["id"], m["expected"], m["got"], m["note"])
        console.print(misses)
    if out:
        out.write_text(report.to_markdown())
        console.print(f"Wrote {out}")


@app.command()
def report():
    """Summary of routed leads in the decision log."""
    from .store import DecisionStore, dumps

    store = DecisionStore(Settings.from_env(demo=True).db_path)
    console.print_json(dumps(store.report()))


@app.command()
def mcp(demo: bool | None = DemoOpt):
    """Start the MCP server on stdio, for Claude Desktop, Claude Code or any MCP client."""
    from .mcp_server import build_server

    build_server(LeadRouter(Settings.from_env(demo=demo))).run("stdio")


if __name__ == "__main__":
    app()
