"""Live provider: reads the lead's public website for a summary and tech-stack signals.

Firmographics (size, industry) need a data vendor, so lookup_company delegates to a fallback provider.
Domains come from a public form, so every fetch is checked against private and internal addresses first.
"""

from __future__ import annotations

import html
import ipaddress
import re
import socket

import httpx

from ..models import Company
from .base import EnrichmentProvider

DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")

# Script and markup fingerprints that reveal a tool on a public page.
TECH_SIGNATURES = {
    "HubSpot": ["js.hs-scripts.com", "js.hsforms.net", "hs-analytics"],
    "Segment": ["cdn.segment.com", "analytics.js"],
    "Salesforce": ["force.com", "pardot.com", "salesforce.com"],
    "Stripe": ["js.stripe.com"],
    "Snowflake": ["snowflake.com"],
    "Shopify": ["cdn.shopify.com"],
    "Marketo": ["munchkin.marketo.net"],
    "Intercom": ["widget.intercom.io"],
}


def _is_public_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            return False
    return True


class HttpProvider:
    def __init__(self, fallback: EnrichmentProvider, timeout: float = 5.0):
        self._fallback = fallback
        self._timeout = timeout
        self._cache: dict[str, str | None] = {}

    def _fetch(self, domain: str) -> str | None:
        domain = domain.strip().lower()
        if domain in self._cache:
            return self._cache[domain]
        page = None
        if DOMAIN_RE.match(domain) and _is_public_host(domain):
            try:
                # No redirects: a redirect could point at an internal address we have not checked.
                r = httpx.get(f"https://{domain}", timeout=self._timeout, follow_redirects=False,
                              headers={"User-Agent": "inbound-lead-router/0.1"})
                if r.status_code == 200:
                    page = r.text[:300_000]
            except httpx.HTTPError:
                page = None
        self._cache[domain] = page
        return page

    def lookup_company(self, domain: str) -> Company | None:
        return self._fallback.lookup_company(domain)

    def website_summary(self, domain: str) -> str | None:
        page = self._fetch(domain)
        if not page:
            return self._fallback.website_summary(domain)
        title = re.search(r"<title[^>]*>(.*?)</title>", page, re.I | re.S)
        desc = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']', page, re.I | re.S)
        parts = [html.unescape(m.group(1)).strip() for m in (title, desc) if m]
        return " | ".join(p for p in parts if p)[:500] or None

    def tech_stack(self, domain: str) -> list[str]:
        page = self._fetch(domain)
        if not page:
            return self._fallback.tech_stack(domain)
        lowered = page.lower()
        return [tool for tool, sigs in TECH_SIGNATURES.items() if any(s in lowered for s in sigs)]
