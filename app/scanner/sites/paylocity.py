"""Paylocity."""
from __future__ import annotations

import re

from scanner.net import _save_debug, hget
from scanner.parse import _clean_loc, _date_any, _json_after, _text, _walk
from scanner.source import posting, Source


def fetch_paylocity(p, terms):
    r = hget(f"https://recruiting.paylocity.com/Recruiting/Jobs/All/{p['guid']}")
    r.raise_for_status()
    data = _json_after(r.text, r"window\.pageData\s*=\s*")
    jobs = {}
    for o in _walk(data or {}):
        if isinstance(o, dict) and o.get("JobId") and isinstance(o.get("JobTitle"), str):
            jl = o.get("JobLocation") or {}
            loc = o.get("LocationName") or (", ".join(str(x) for x in (jl.get("City"), jl.get("State")) if x)
                                            if isinstance(jl, dict) else "")
            if o.get("IsRemote"):
                loc = (str(loc) + " (Remote)").strip()
            jid = str(o["JobId"])
            jobs[jid] = posting(jid, o["JobTitle"], _clean_loc(loc), f"https://recruiting.paylocity.com/Recruiting/Jobs/Details/{jid}",
                           _date_any(o.get("PublishedDate") or o.get("CreatedDate")))
    if not jobs:  # older page layout: read the job links
        for m in re.finditer(r'href="[^"]*/Recruiting/Jobs/Details/(\d+)[^"]*"[^>]*>(.*?)</a>', r.text, re.S):
            jid, title = m.group(1), _text(m.group(2))
            if title and jid not in jobs:
                jobs[jid] = posting(jid, title, "", f"https://recruiting.paylocity.com/Recruiting/Jobs/Details/{jid}", None)
    if not jobs:
        _save_debug("paylocity", r.text)
    return list(jobs.values())


SOURCE = Source("Paylocity", fetch_paylocity, whole_list=True, web_page=True)
