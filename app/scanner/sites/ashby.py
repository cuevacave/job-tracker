"""Ashby."""
from __future__ import annotations

from scanner.net import get
from scanner.parse import _iso
from scanner.source import posting, Source


def fetch_ashby(p, terms):
    r = get(f"https://api.ashbyhq.com/posting-api/job-board/{p['org']}")
    r.raise_for_status()
    out = []
    for j in r.json().get("jobs") or []:
        loc = j.get("location") or ""
        if j.get("isRemote") or str(j.get("workplaceType") or "").lower() == "remote":
            loc = (loc + " (Remote)").strip()
        out.append(posting(j.get("id"), j.get("title"), loc, j.get("jobUrl"), _iso(j.get("publishedAt"))))
    return out


SOURCE = Source("Ashby", fetch_ashby, whole_list=True)
