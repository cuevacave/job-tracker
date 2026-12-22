"""Greenhouse."""
from __future__ import annotations

from scanner.net import get
from scanner.parse import _iso
from scanner.source import posting, Source


def fetch_greenhouse(p, terms):
    r = get(f"https://boards-api.greenhouse.io/v1/boards/{p['board']}/jobs")
    r.raise_for_status()
    return [posting(j.get("id"), j.get("title"), (j.get("location") or {}).get("name"), j.get("absolute_url"),
               _iso(j.get("first_published") or j.get("updated_at"))) for j in r.json().get("jobs") or []]


SOURCE = Source("Greenhouse", fetch_greenhouse, whole_list=True)
