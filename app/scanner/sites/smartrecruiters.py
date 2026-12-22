"""SmartRecruiters."""
from __future__ import annotations

import time

from scanner import net
from scanner.net import get
from scanner.parse import _iso
from scanner.source import posting, Source


def fetch_smartrecruiters(p, terms):
    """Searches by your keywords (and US only) so big companies like AECOM aren't cut off at the first 1,000 postings."""
    out = {}

    def read(q, max_rows):
        offset = 0
        while offset < max_rows:
            params = {"limit": 100, "offset": offset}
            if q:
                params["q"] = q
            if net.US_ONLY:
                params["country"] = "us"
            r = get(f"https://api.smartrecruiters.com/v1/companies/{p['company']}/postings", params=params)
            r.raise_for_status()
            data = r.json()
            rows = data.get("content") or []
            for j in rows:
                loc = j.get("location") or {}
                text = ", ".join(x for x in (loc.get("city"), loc.get("region")) if x)
                country = str(loc.get("country") or "")
                if country and country.lower() not in ("us", "usa"):
                    text = f"{text}, {country.upper()}"
                if loc.get("remote"):
                    text = (text + " (Remote)").strip()
                jid = str(j.get("id"))
                out[jid] = posting(jid, j.get("name"), text, f"https://jobs.smartrecruiters.com/{p['company']}/{jid}",
                              _iso(j.get("releasedDate") or ""))
            offset += 100
            if not rows or offset >= int(data.get("totalFound") or 0):
                break

    read("", 300)  # the newest postings of every kind
    for t in [t for t in terms if t]:
        read(t, 300)
        time.sleep(0.2)
    return list(out.values())


SOURCE = Source("SmartRecruiters", fetch_smartrecruiters)
