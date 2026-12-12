"""HTTP API.

POST /route          -> decision only (n8n calls this and runs its own Slack/CRM nodes)
POST /webhooks/lead  -> decision + the service's own sinks (console, CRM file, Slack)
GET  /decisions, /decisions/{lead_id}, /report, /health
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.concurrency import run_in_threadpool

from . import __version__
from .config import Settings
from .core import LeadRouter
from .models import Lead, Queue, RoutingResult

state: dict[str, LeadRouter] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    state["router"] = LeadRouter(Settings.from_env())
    yield
    state.pop("router").store.close()


app = FastAPI(title="Inbound Lead Router", version=__version__, lifespan=lifespan)


def _router() -> LeadRouter:
    return state["router"]


@app.get("/health")
def health() -> dict:
    r = _router()
    return {"ok": True, "demo": r.settings.demo, "model": r.llm.model, "provider": r.settings.provider}


@app.post("/route", response_model=RoutingResult)
async def route_lead(lead: Lead) -> RoutingResult:
    return await run_in_threadpool(_router().route, lead, notify=False)


@app.post("/webhooks/lead", response_model=RoutingResult)
async def webhook_lead(lead: Lead) -> RoutingResult:
    return await run_in_threadpool(_router().route, lead, notify=True)


@app.get("/decisions", response_model=list[RoutingResult])
def decisions(queue: Queue | None = None, limit: int = Query(50, ge=1, le=500)) -> list[RoutingResult]:
    return _router().store.list(queue=queue, limit=limit)


@app.get("/decisions/{lead_id}", response_model=RoutingResult)
def decision(lead_id: str) -> RoutingResult:
    found = _router().store.get(lead_id)
    if not found:
        raise HTTPException(404, "no decision for that lead")
    return found


@app.get("/report")
def report() -> dict:
    return _router().store.report()
