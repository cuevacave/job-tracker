"""Phenom career sites."""
from __future__ import annotations

import re
from urllib.parse import parse_qsl

from scanner.net import _paged, BOARD_SIZE, hget
from scanner.parse import _clean_loc, _date_any, _json_after, _walk
from scanner.source import posting, Source


def parse_phenom(html, p):
    data = _json_after(html, r"phApp\.ddo\s*=\s*")
    m = re.search(r'"totalHits"\s*:\s*(\d+)', html)
    if m:  # the first request of a scan is unfiltered, so the first count seen is the board size
        BOARD_SIZE.setdefault("Phenom", int(m.group(1)))
    jobs = {}
    for o in _walk(data or {}):
        if not (isinstance(o, dict) and isinstance(o.get("title"), str) and (o.get("jobId") or o.get("jobSeqNo"))
                and any(k in o for k in ("city", "location", "cityState", "cityStateCountry", "multi_location", "applyUrl"))):
            continue
        jid = str(o.get("jobId") or o.get("jobSeqNo"))
        if jid in jobs:
            continue
        loc = o.get("location") or o.get("cityStateCountry") or ", ".join(
            str(x) for x in (o.get("city"), o.get("state")) if x)
        if isinstance(loc, list):
            loc = "; ".join(str(x) for x in loc[:3])
        country = str(o.get("country") or "")
        if country and country.lower() not in ("united states", "united states of america", "usa", "us") \
                and country.lower() not in str(loc).lower():
            loc = f"{loc}, {country}"
        slug = re.sub(r"[^A-Za-z0-9]+", "-", o["title"]).strip("-")
        jobs[jid] = posting(jid, o["title"], _clean_loc(loc), f"https://{p['host']}{p.get('loc') or ''}/job/{jid}/{slug}",
                       _date_any(o.get("postedDate") or o.get("dateCreated") or o.get("postedOn")))
    return list(jobs.values())


def fetch_phenom(p, terms):
    def page(term, n):
        extra = {k: v for k, v in parse_qsl(p.get("q") or "") if k not in ("keywords", "from", "s")}
        r = hget(f"https://{p['host']}{p.get('loc') or ''}/search-results",
                params={**extra, "keywords": term, "from": n * 10, "s": 1})
        r.raise_for_status()
        return r.text, parse_phenom(r.text, p)
    return _paged("Phenom", terms, page, 10, max_pages=5)


SOURCE = Source("Phenom", fetch_phenom, web_page=True)
