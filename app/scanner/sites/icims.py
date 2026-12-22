"""iCIMS."""
from __future__ import annotations

import re

import requests

from scanner.net import _paged, hget
from scanner.parse import _date_any, _slug_title, _text
from scanner.source import posting, Source


def parse_icims(html, p):
    jobs = {}
    for m in re.finditer(r'href="((?:https?://[^"/]+)?/jobs/(\d+)/([^/"?]+)/job)[^"]*"', html):
        href, jid, slug = m.groups()
        if jid in jobs:
            continue
        seg = html[m.start():m.start() + 3000]
        tm = re.search(r"<h[23][^>]*>(.*?)</h[23]>", seg, re.S)
        title = _text(tm.group(1)) if tm else _slug_title(requests.utils.unquote(slug))
        txt = _text(seg)
        lm = re.search(r"\b(?:US|USA)-([A-Z]{2})-([A-Z][\w.'-]*(?: [A-Z][\w.'-]*){0,2})", txt) \
            or re.search(r"Location\s*:?\s*([A-Z][\w .'-]+, [A-Z]{2})\b", txt)
        loc = (f"{lm.group(2)}, {lm.group(1)}" if lm and lm.lastindex == 2 else lm.group(1)) if lm else ""
        loc = re.sub(r"\s+(?:Posted|Category|ID|Type|Job|Date|Overview|Department)\b.*?(?=,|$)", "", loc)
        dm = re.search(r"Posted Date\s*:?\s*([^|]{4,24}?)(?:\s{2}|$|Category|Location|ID)", txt) \
            or re.search(r"\d{1,2}/\d{1,2}/\d{4}", txt)
        posted = _date_any(dm.group(1) if dm and dm.lastindex else (dm.group(0) if dm else ""))
        link = href if href.startswith("http") else f"https://{p['host']}{href}"
        jobs[jid] = posting(jid, title, loc, link, posted)
    return list(jobs.values())


def fetch_icims(p, terms):
    def page(term, n):
        r = hget(f"https://{p['host']}/jobs/search", params={"ss": 1, "searchKeyword": term, "in_iframe": 1, "pr": n})
        r.raise_for_status()
        return r.text, parse_icims(r.text, p)
    return _paged("iCIMS", terms, page, 15, max_pages=3)


SOURCE = Source("iCIMS", fetch_icims, web_page=True)
