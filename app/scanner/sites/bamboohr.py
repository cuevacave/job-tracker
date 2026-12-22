"""BambooHR."""
from __future__ import annotations

from scanner.net import get
from scanner.parse import _date_any
from scanner.source import posting, Source


def fetch_bamboohr(p, terms):
    r = get(f"https://{p['sub']}.bamboohr.com/careers/list")
    r.raise_for_status()
    out = []
    for j in (r.json() or {}).get("result") or []:
        loc = j.get("location") or j.get("atsLocation") or {}
        text = ", ".join(str(x) for x in (loc.get("city"), loc.get("state")) if x) if isinstance(loc, dict) else str(loc)
        if j.get("isRemote") or "remote" in str(j.get("locationType") or "").lower():
            text = (text + " (Remote)").strip()
        out.append(posting(j.get("id"), j.get("jobOpeningName"), text, f"https://{p['sub']}.bamboohr.com/careers/{j.get('id')}",
                      _date_any(j.get("datePosted"))))
    return out


SOURCE = Source("BambooHR", fetch_bamboohr, whole_list=True, web_page=True)
