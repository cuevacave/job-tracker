"""Radancy / TalentBrew career sites."""
from __future__ import annotations

import re
import time

from scanner.net import get
from scanner.parse import _text
from scanner.source import posting, Source


def fetch_radancy(p, terms):
    """Radancy / TalentBrew career sites (careers.l3harris.com): keyword searches, 100 results a page.
    These lists show no posted dates, so 'new' means not shown to you before."""
    out = {}
    for term in [t for t in terms if t] or [""]:
        for page in range(1, 4):
            r = get(f"https://{p['host']}{p.get('path') or '/search-jobs/results'}",
                    params={"ActiveFacetID": 0, "CurrentPage": page, "RecordsPerPage": 100, "Keywords": term,
                            "SearchResultsModuleName": "Search Results", "SearchType": 1})
            r.raise_for_status()
            html = (r.json() or {}).get("results") or ""
            rows = re.findall(r'<a href="([^"]+/job/[^"]+)"[^>]*data-job-id="(\d+)"[^>]*>(.*?)</a>', html, re.S)
            for href, jid, inner in rows:
                tm = re.search(r"<h2[^>]*>(.*?)</h2>", inner, re.S)
                lm = re.search(r'class="[^"]*job-location[^"]*"[^>]*>(.*?)<', inner, re.S)
                loc = _text(lm.group(1)) if lm else ""
                loc = re.sub(r"^(.+?), [^,]+, ([A-Z]{2})$", r"\1, \2", loc)  # 'Palm Bay, Brevard, FL'
                out.setdefault(jid, posting(jid, _text(tm.group(1)) if tm else "", loc, f"https://{p['host']}{href}", None))
            if len(rows) < 100:
                break
            time.sleep(0.5)
        time.sleep(0.3)
    return list(out.values())


SOURCE = Source("Radancy", fetch_radancy)
