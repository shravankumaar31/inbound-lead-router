"""SQLite decision log: one row per lead, with inputs, tool calls, scores, route, latency and cost.

Also holds round-robin counters so assignment survives restarts. Swap for Postgres when you outgrow it.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from typing import Any

from .models import RoutingResult

SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
    lead_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    email TEXT, domain TEXT,
    tier TEXT, rule_tier TEXT, score INTEGER, confidence REAL, qualification_source TEXT,
    queue TEXT, owner TEXT, segment TEXT, territory TEXT, sla_minutes INTEGER,
    latency_ms INTEGER, input_tokens INTEGER, output_tokens INTEGER, cost_usd REAL, model TEXT,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rr_counters (pool TEXT PRIMARY KEY, idx INTEGER NOT NULL);
"""


class DecisionStore:
    def __init__(self, path: str = "decisions.db"):
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._conn.executescript(SCHEMA)

    def next_index(self, pool: str, size: int) -> int:
        with self._lock, self._conn:
            row = self._conn.execute("SELECT idx FROM rr_counters WHERE pool = ?", (pool,)).fetchone()
            idx = row["idx"] if row else 0
            self._conn.execute("INSERT INTO rr_counters (pool, idx) VALUES (?, ?) "
                               "ON CONFLICT(pool) DO UPDATE SET idx = excluded.idx", (pool, idx + 1))
        return idx % size

    def save(self, res: RoutingResult) -> None:
        q, rt, u = res.qualification, res.route, res.usage
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO decisions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (res.lead.id, res.created_at, res.lead.email, res.lead.domain, q.tier, q.score.rule_tier,
                 q.score.total, q.confidence, q.source, rt.queue, rt.owner, rt.segment, rt.territory,
                 rt.sla_minutes, res.latency_ms, u.input_tokens, u.output_tokens, u.cost_usd, u.model,
                 res.model_dump_json()),
            )

    def get(self, lead_id: str) -> RoutingResult | None:
        with self._lock:
            row = self._conn.execute("SELECT payload FROM decisions WHERE lead_id = ?", (lead_id,)).fetchone()
        return RoutingResult.model_validate_json(row["payload"]) if row else None

    def list(self, queue: str | None = None, limit: int = 50) -> list[RoutingResult]:
        sql, args = "SELECT payload FROM decisions", []
        if queue:
            sql, args = sql + " WHERE queue = ?", [queue]
        sql += " ORDER BY created_at DESC LIMIT ?"
        with self._lock:
            rows = self._conn.execute(sql, [*args, limit]).fetchall()
        return [RoutingResult.model_validate_json(r["payload"]) for r in rows]

    def report(self) -> dict[str, Any]:
        with self._lock:
            c = self._conn
            totals = dict(c.execute(
                "SELECT COUNT(*) AS leads, ROUND(AVG(latency_ms)) AS avg_latency_ms, "
                "ROUND(SUM(cost_usd), 6) AS total_cost_usd, ROUND(AVG(cost_usd), 6) AS avg_cost_usd "
                "FROM decisions").fetchone())
            by_queue = {r["queue"]: r["n"] for r in c.execute(
                "SELECT queue, COUNT(*) AS n FROM decisions GROUP BY queue ORDER BY n DESC")}
            by_tier = {r["tier"]: r["n"] for r in c.execute(
                "SELECT tier, COUNT(*) AS n FROM decisions GROUP BY tier ORDER BY tier")}
            by_owner = {r["owner"]: r["n"] for r in c.execute(
                "SELECT owner, COUNT(*) AS n FROM decisions WHERE queue = 'sales' GROUP BY owner ORDER BY n DESC")}
            overrides = c.execute("SELECT COUNT(*) FROM decisions WHERE tier != rule_tier").fetchone()[0]
            by_model = {r["model"] or "unknown": {
                "leads": r["n"], "total_cost_usd": r["cost"], "avg_cost_usd": r["avg_cost"],
                "avg_latency_ms": r["avg_latency"], "agent_overrode_rules": r["overrides"]}
                for r in c.execute(
                    "SELECT model, COUNT(*) AS n, ROUND(SUM(cost_usd), 6) AS cost, "
                    "ROUND(AVG(cost_usd), 6) AS avg_cost, ROUND(AVG(latency_ms)) AS avg_latency, "
                    "SUM(tier != rule_tier) AS overrides "
                    "FROM decisions GROUP BY model ORDER BY n DESC")}
        return {**totals, "by_queue": by_queue, "by_tier": by_tier, "sales_by_owner": by_owner,
                "agent_overrode_rules": overrides, "by_model": by_model}

    def close(self) -> None:
        self._conn.close()


def dumps(obj: Any) -> str:
    return json.dumps(obj, indent=2, default=str)
