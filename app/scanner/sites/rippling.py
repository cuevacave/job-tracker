"""Rippling."""
from __future__ import annotations

from scanner.net import _save_debug, get, hget
from scanner.parse import _clean_loc, _date_any, _json_after, _walk
from scanner.source import posting, Source


def fetch_rippling(p, terms):
    slug, data = p["slug"], None
    try:
        r = get(f"https://api.rippling.com/platform/api/ats/v1/board/{slug}/jobs")
        if r.ok:
            data = r.json()
    except Exception:
        data = None
    if not data:
        r = hget(f"https://ats.rippling.com/{slug}/jobs")
        r.raise_for_status()
        data = _json_after(r.text, r'<script id="__NEXT_DATA__"[^>]*>')
        if not data:
            _save_debug("rippling", r.text)
    jobs = {}
    for o in _walk(data or {}):
        if not isinstance(o, dict):
            continue
        jid = o.get("uuid") or (o.get("id") if ("workLocation" in o or "locations" in o) else None)
        title = o.get("name") or o.get("title")
        if not jid or not isinstance(title, str) or str(jid) in jobs:
            continue
        wl = o.get("workLocation") or {}
        loc = wl.get("label") if isinstance(wl, dict) else str(wl or "")
        if not loc and isinstance(o.get("locations"), list):
            loc = "; ".join(str(x.get("name") if isinstance(x, dict) else x) for x in o["locations"][:3])
        link = o.get("url") if str(o.get("url") or "").startswith("http") else f"https://ats.rippling.com/{slug}/jobs/{jid}"
        jobs[str(jid)] = posting(jid, title, _clean_loc(loc), link, _date_any(o.get("createdOn") or o.get("postedDate")))
    return list(jobs.values())


SOURCE = Source("Rippling", fetch_rippling, whole_list=True, web_page=True)
