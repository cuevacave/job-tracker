"""Google's own search page. The results are inside the page itself; if the layout ever changes, the page is saved to
app/debug so the reader can be fixed."""
from __future__ import annotations

import json
import re

from scanner.net import _search_site, BOARD_SIZE
from scanner.parse import _slug_title, _text, _ts, _walk
from scanner.source import posting, Source

_GLOC = re.compile(r"^[A-Z][\w .'-]+, (?:[A-Z]{2}, )?(?:USA|[A-Z][a-z]+(?: [A-Z][a-z]+)*)$")


def _google_from_array(a):
    """One job from Google's embedded data: [id, title, apply url, ..., locations..., [seconds, nanos] ...]."""
    if not (isinstance(a, list) and len(a) > 3 and isinstance(a[0], str) and re.fullmatch(r"\d{12,22}", a[0])
            and isinstance(a[1], str) and 3 < len(a[1]) < 160):
        return None
    locs, posted = [], None
    for o in _walk(a[2:]):
        if isinstance(o, str) and _GLOC.match(o) and o not in locs and len(o) < 60:
            locs.append(o)
        elif isinstance(o, list) and len(o) == 2 and all(isinstance(x, int) for x in o) and 1.4e9 < o[0] < 2.2e9:
            posted = posted or _ts(o[0])
    slug = re.sub(r"[^a-z0-9]+", "-", a[1].lower()).strip("-")
    return posting(a[0], a[1], "; ".join(l.replace(", USA", "") for l in locs[:4]),
              f"https://www.google.com/about/careers/applications/jobs/results/{a[0]}-{slug}", posted)


def parse_google(html):
    jobs = {}
    for m in re.finditer(r"AF_initDataCallback\((\{.*?\})\);?\s*</script>", html, re.S):
        dm = re.search(r"data:(\[.*\])\s*,\s*sideChannel", m.group(1), re.S) or re.search(r"data:(\[.*\])", m.group(1), re.S)
        if not dm:
            continue
        try:
            data = json.loads(dm.group(1))
        except Exception:
            continue
        for o in _walk(data):
            j = _google_from_array(o)
            if j and j["id"] not in jobs:
                jobs[j["id"]] = j
    if jobs:
        return list(jobs.values())
    # fallback: the result links in the page
    for m in re.finditer(r'href="(?:\./|/about/careers/applications/|https://www\.google\.com/about/careers/applications/)?'
                         r'jobs/results/(\d{12,22})-([\w-]+)[^"]*"', html):
        jid, slug = m.groups()
        if jid in jobs:
            continue
        before = html[max(0, m.start() - 3000):m.start()]
        hs = re.findall(r"<h3[^>]*>(.*?)</h3>", before, re.S)
        title = _text(hs[-1]) if hs else _slug_title(slug)
        locs = [x for x in (_text(t) for t in re.findall(r"<span[^>]*>([^<]{4,60})</span>", before[-1500:])) if _GLOC.match(x)]
        jobs[jid] = posting(jid, title, "; ".join(l.replace(", USA", "") for l in dict.fromkeys(locs)),
                       f"https://www.google.com/about/careers/applications/jobs/results/{jid}-{slug}", None)
    return list(jobs.values())


def fetch_google(p, terms):
    BOARD_SIZE["Google"] = 10**5
    return _search_site("Google", "https://www.google.com/about/careers/applications/jobs/results/", "q",
                        {"location": "United States", "sort_by": "date"}, parse_google, terms)


SOURCE = Source("Google", fetch_google, web_page=True, weekly_search=True)
