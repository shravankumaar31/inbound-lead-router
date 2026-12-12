from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from leadrouter.config import ROOT, Settings, load_icp, load_routing
from leadrouter.core import LeadRouter
from leadrouter.providers import FixtureProvider
from leadrouter.store import DecisionStore


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return replace(Settings.from_env(demo=True), db_path=":memory:", crm_out_path=tmp_path / "crm.jsonl",
                   slack_webhook_url=None, provider="fixtures")


@pytest.fixture
def icp():
    return load_icp(ROOT / "config")


@pytest.fixture
def routing_cfg():
    return load_routing(ROOT / "config")


@pytest.fixture
def provider():
    return FixtureProvider(ROOT / "fixtures" / "companies.json")


@pytest.fixture
def router(settings) -> LeadRouter:
    return LeadRouter(settings, store=DecisionStore(":memory:"))
