"""Apple's own search page. The results are inside the page itself; if the layout ever changes, the page is saved to
app/debug so the reader can be fixed."""
from __future__ import annotations

import re

from scanner.net import _search_site, BOARD_SIZE
from scanner.parse import _date_any, _json_blobs, _slug_title, _text, _walk
from scanner.source import posting, Source


def parse_apple(html):
    jobs = {}
    for blob in _json_blobs(html):
        for o in _walk(blob):
            if isinstance(o, dict) and o.get("postingTitle") and (o.get("positionId") or o.get("id")):
                pid = str(o.get("positionId") or o.get("id"))
                locs = o.get("locations") or []
                names = [", ".join(x for x in ((l.get("city") or l.get("name")), l.get("stateProvince") or l.get("state")) if x)
                         for l in locs if isinstance(l, dict)]
                if locs and isinstance(locs[0], dict) and str(locs[0].get("countryName") or "").lower() \
                        not in ("", "united states", "united states of america", "usa"):
                    names = [f"{n}, {locs[0].get('countryName')}" for n in names if n]
                slug = o.get("transformedPostingTitle") or re.sub(r"[^a-z0-9]+", "-", o["postingTitle"].lower()).strip("-")
                loc = "; ".join(n for n in names if n)
                if o.get("homeOffice") or re.search(r"remote|home office", loc, re.I):
                    loc = (loc + " (Remote)").strip()
                jobs[pid] = posting(pid, o["postingTitle"], loc, f"https://jobs.apple.com/en-us/details/{pid}/{slug}",
                               _date_any(o.get("postDateInGMT") or o.get("postingDate")))
    if jobs:
        return list(jobs.values())
    # fallback: read the result links in the page
    for m in re.finditer(r'href="(?:https://jobs\.apple\.com)?(/[a-z]{2}-[a-z]{2}/details/([\w-]+)/([\w-]+))[^"]*"[^>]*>(.*?)</a>(.{0,1500})',
                         html, re.S):
        path, pid, slug, label, after = m.groups()
        if pid in jobs:
            continue
        title = _text(label) or _slug_title(slug)
        tail = _text(after)
        dm = re.search(r"[A-Z][a-z]{2} \d{1,2}, \d{4}", tail)
        lm = re.search(r"Location\s*:?\s*([A-Z][\w .'-]+(?:, [\w .'-]+)?)", tail)
        jobs[pid] = posting(pid, title, lm.group(1) if lm else "", f"https://jobs.apple.com{path}",
                       _date_any(dm.group(0)) if dm else None)
    return list(jobs.values())


def fetch_apple(p, terms):
    BOARD_SIZE["Apple"] = 10**5
    return _search_site("Apple", "https://jobs.apple.com/en-us/search", "search",
                        {"sort": "newest", "location": "united-states-USA"}, parse_apple, terms, short=0)


SOURCE = Source("Apple", fetch_apple, web_page=True, weekly_search=True)
