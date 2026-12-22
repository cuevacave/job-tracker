"""Breezy HR."""
from __future__ import annotations

import re

from scanner.net import _save_debug, get, hget
from scanner.parse import _clean_loc, _date_any, _text
from scanner.source import posting, Source


def fetch_breezy(p, terms):
    """Breezy HR: every company board has a public JSON list at <company>.breezy.hr/json."""
    base = f"https://{p['sub']}.breezy.hr"
    jobs = {}
    data = None
    try:
        r = get(f"{base}/json")
        if r.ok:
            data = r.json()
    except Exception:
        data = None
    for j in data if isinstance(data, list) else []:
        loc = j.get("location") or {}
        if isinstance(loc, dict):
            st = loc.get("state") or {}
            text = loc.get("name") or ", ".join(str(x) for x in (loc.get("city"), st.get("id") if isinstance(st, dict) else st) if x)
            country = (loc.get("country") or {}).get("name") if isinstance(loc.get("country"), dict) else loc.get("country")
            if country and not re.search(r"united states|^us$|^usa$", str(country), re.I) and str(country) not in text:
                text = f"{text}, {country}"
            if loc.get("is_remote"):
                text = (text + " (Remote)").strip()
        else:
            text = str(loc)
        jid = str(j.get("id") or j.get("friendly_id"))
        link = j.get("url") or f"{base}/p/{j.get('friendly_id') or jid}"
        jobs[jid] = posting(jid, j.get("name"), _clean_loc(text), link, _date_any(j.get("published_date")))
    if not jobs:  # no JSON list: read the board page
        r = hget(base + "/")
        for m in re.finditer(r'<a[^>]+href="(/p/([\w-]+))"[^>]*>(.*?)</a>', r.text, re.S):
            href, fid, inner = m.groups()
            tm = re.search(r"<h2[^>]*>(.*?)</h2>", inner, re.S)
            title = _text(tm.group(1)) if tm else _text(inner)
            lm = re.search(r'class="[^"]*location[^"]*"[^>]*>(.*?)</li>', inner, re.S)
            if title and fid not in jobs:
                jobs[fid] = posting(fid, title, _clean_loc(_text(lm.group(1))) if lm else "", base + href, None)
        if not jobs:
            _save_debug("breezy", r.text)
    return list(jobs.values())


SOURCE = Source("Breezy", fetch_breezy, whole_list=True, web_page=True)
