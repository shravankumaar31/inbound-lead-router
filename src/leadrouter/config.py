"""Loads the YAML rules (config/*.yaml) and runtime settings (environment variables)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[2]


class Seller(BaseModel):
    name: str
    product: str


class Target(BaseModel):
    employees: dict[str, int]
    industries: list[str]
    countries: list[str]
    tech_signals: list[str]


class IcpConfig(BaseModel):
    seller: Seller
    target: Target
    weights: dict[str, float]
    tiers: dict[str, int]
    competitors: list[str] = Field(default_factory=list)
    personas: dict[str, list[str]]
    review_confidence_threshold: float = 0.6


class Segment(BaseModel):
    name: str
    min_employees: int


class RoutingConfig(BaseModel):
    segments: list[Segment]
    territories: dict[str, list[str]]
    default_territory: str = "ROW"
    owners: dict[str, dict[str, list[str]]]
    existing_accounts: dict[str, str] = Field(default_factory=dict)
    review_owner: str
    nurture_owner: str
    sla_minutes: dict[str, int]


def _load(path: Path) -> dict:
    with path.open() as f:
        return yaml.safe_load(f)


def load_icp(config_dir: Path) -> IcpConfig:
    return IcpConfig.model_validate(_load(config_dir / "icp.yaml"))


def load_routing(config_dir: Path) -> RoutingConfig:
    cfg = RoutingConfig.model_validate(_load(config_dir / "routing.yaml"))
    cfg.segments.sort(key=lambda s: s.min_employees, reverse=True)
    return cfg


@dataclass(frozen=True)
class Settings:
    config_dir: Path
    fixtures_dir: Path
    db_path: str
    model: str
    provider: str  # "fixtures" | "http"
    demo: bool  # True = scripted fake agent, no API calls
    slack_webhook_url: str | None
    crm_out_path: Path

    @classmethod
    def from_env(cls, demo: bool | None = None) -> Settings:
        if demo is None:
            flag = os.getenv("LEADROUTER_DEMO", "").strip().lower()
            if flag in {"1", "true", "yes"}:
                demo = True
            elif flag in {"0", "false", "no"}:
                demo = False  # live: the SDK also finds credentials from `ant auth login`
            else:
                demo = not (os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))
        return cls(
            config_dir=Path(os.getenv("LEADROUTER_CONFIG_DIR", ROOT / "config")),
            fixtures_dir=Path(os.getenv("LEADROUTER_FIXTURES_DIR", ROOT / "fixtures")),
            db_path=os.getenv("LEADROUTER_DB", "decisions.db"),
            model=os.getenv("LEADROUTER_MODEL", "claude-haiku-5-5"),
            provider=os.getenv("LEADROUTER_PROVIDER", "fixtures"),
            demo=demo,
            slack_webhook_url=os.getenv("SLACK_WEBHOOK_URL") or None,
            crm_out_path=Path(os.getenv("LEADROUTER_CRM_OUT", "out/crm_upserts.jsonl")),
        )
