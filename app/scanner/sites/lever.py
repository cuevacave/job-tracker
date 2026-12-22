"""Lever."""
from __future__ import annotations

from scanner.net import get
from scanner.parse import _ts
from scanner.source import posting, Source


def fetch_lever(p, terms):
    api = "api.eu.lever.co" if p.get("eu") else "api.lever.co"
    r = get(f"https://{api}/v0/postings/{p['company']}", params={"mode": "json"})
    r.raise_for_status()
    out = []
    for j in r.json() or []:
        cat = j.get("categories") or {}
        loc = cat.get("location") or ", ".join(cat.get("allLocations") or [])
        if str(j.get("workplaceType") or "").lower() == "remote":
            loc = (loc + " (Remote)").strip()
        out.append(posting(j.get("id"), j.get("text"), loc, j.get("hostedUrl"), _ts(j.get("createdAt"))))
    return out


SOURCE = Source("Lever", fetch_lever, whole_list=True)
