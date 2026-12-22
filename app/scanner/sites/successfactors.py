"""SuccessFactors career sites."""
from __future__ import annotations

import re

from scanner.net import _paged, BOARD_SIZE, hget
from scanner.parse import _clean_loc, _date_any, _text
from scanner.source import posting, Source


def parse_successfactors(html, p):
    base = f"https://{p['host']}"
    m = re.search(r"Results?\s+(?:<[^>]+>\s*)*\d+\s*(?:<[^>]+>\s*)*[–-]\s*(?:<[^>]+>\s*)*\d+\s*(?:<[^>]+>\s*)*of\s*(?:<[^>]+>\s*)*([\d,]+)", html)
    if m:
        BOARD_SIZE.setdefault("SuccessFactors", int(m.group(1).replace(",", "")))
    jobs = {}
    rows = re.findall(r'<tr[^>]*class="[^"]*data-row[^"]*"[^>]*>(.*?)</tr>', html, re.S)
    chunks = rows or [html]
    for chunk in chunks:
        for m in re.finditer(r'<a[^>]+href="([^"]*/job/[^"]*?/(\d{5,})/?)"[^>]*>(.*?)</a>', chunk, re.S):
            href, jid, label = m.groups()
            title = _text(label)
            if not title or jid in jobs or len(title) > 150:
                continue
            tail = chunk[m.end():] if rows else chunk[m.end():m.end() + 2500]
            lm = re.search(r'class="[^"]*jobLocation[^"]*"[^>]*>(.*?)</span>', tail, re.S)
            dm = re.search(r'class="[^"]*jobDate[^"]*"[^>]*>(.*?)</span>', tail, re.S)
            jobs[jid] = posting(jid, title, _clean_loc(_text(lm.group(1))) if lm else "",
                           href if href.startswith("http") else base + href, _date_any(_text(dm.group(1))) if dm else None)
    return list(jobs.values())


def fetch_successfactors(p, terms):
    base = f"https://{p['host']}{p.get('prefix') or ''}"

    def page(term, n):
        r = hget(f"{base}/search/", params={"q": term, "sortColumn": "referencedate", "sortDirection": "desc",
                                           "startrow": n * 25})
        r.raise_for_status()
        return r.text, parse_successfactors(r.text, p)
    return _paged("SuccessFactors", terms, page, 25, max_pages=20)


SOURCE = Source("SuccessFactors", fetch_successfactors, web_page=True)
