"""Arup's own job site."""
from __future__ import annotations

import re
import time

import requests

from scanner.net import _save_debug, DEBUG_DIR, hget
from scanner.parse import _clean_loc, _slug_title, _text
from scanner.source import posting, Source

ARUP_JOB = re.compile(r'href="((?:https://jobs\.arup\.com)?/jobs/([^"/?#]+)-(\d+))"[^>]*>(.*?)</a>', re.S)
ARUP_LOC = re.compile(r"([A-ZÀ-Ý][^,<>]{0,40}(?:,\s*[^,<>]{1,40}){1,2})")
ARUP_END = re.compile(r"\s*\(?\s*and\s+(\d+)\s+additional\s+locations?\s*\)?|\s+(?:Total\s+Views|Views|Apply|Save|Posted|Share)\b|\s{2}|\s*\d")
ARUP_CITY = {"new york": "New York, NY", "washington": "Washington, DC"}  # 'City, United States' names that are also states
ARUP_ROW = re.compile(r'id="job_list_(\d+)"(.*?)(?=id="job_list_\d+"|$)', re.S)


def arup_location(raw):
    """'Madrid, -, Spain' / 'New York, New York, United States and 2 additional locations' -> a place we can map."""
    text = re.sub(r"\s+", " ", _text(raw)).strip()
    m = re.search(r"\s*\(?\s*and\s+(\d+)\s+additional\s+locations?\s*\)?\s*$", text, re.I)
    more = m.group(1) if m else None
    if m:
        text = text[:m.start()]
    parts = [x.strip() for x in text.split(",") if x.strip() and x.strip() != "-"]
    loc = _clean_loc(", ".join(parts))
    return ARUP_CITY.get(loc.lower(), loc) + (f" (+{more} more)" if more else "")


def parse_arup(html):
    """Arup's list: one block per job (id="job_list_<id>") with the link and a 'location' field."""
    jobs = {}
    for jid, block in ARUP_ROW.findall(html):
        lm = re.search(r'<a[^>]+href="([^"]*/jobs/[^"]+)"[^>]*>(.*?)</a>', block, re.S)
        if not lm:
            continue
        title = _text(lm.group(2))
        loc = re.search(r'class="location"[^>]*>(.*?)</span>', block, re.S)
        href = lm.group(1)
        jobs[jid] = posting(jid, title, arup_location(loc.group(1)) if loc else "",
                       href if href.startswith("http") else "https://jobs.arup.com" + href, None)
    return list(jobs.values()) or parse_arup_text(html)


def parse_arup_text(html):
    """Fallback for other page layouts: one entry per job link; each job's location is read only from the text between its link and the next
    job's link, in either 'City, State, Country' or 'City, Country' form."""
    jobs = {}
    found = [m for m in ARUP_JOB.finditer(html)]
    for i, m in enumerate(found):
        href, slug, jid, label = m.groups()
        if jid in jobs:
            continue
        title = _text(label) or _slug_title(requests.utils.unquote(slug))
        if not title or len(title) > 160:
            continue
        nxt = next((f.start() for f in found[i + 1:] if f.group(3) != jid), len(html))
        seg = _text(html[m.end():min(nxt, m.end() + 3000)])
        loc, more = "", None
        lm = ARUP_LOC.search(seg)
        if lm:
            text = lm.group(1)
            e = ARUP_END.search(seg[lm.start():])
            if e and e.start() < len(text):
                text = seg[lm.start():lm.start() + e.start()]
            e2 = re.search(r"\(?\s*and\s+(\d+)\s+additional\s+locations?", seg[lm.start():lm.start() + len(text) + 60], re.I)
            more = e2.group(1) if e2 else None
            text = re.sub(r"\s+New$", "", text.strip())  # a 'New' badge right after the place
            parts = [x.strip() for x in text.split(",") if x.strip() and x.strip() != "-"]
            loc = _clean_loc(", ".join(parts))
            loc = ARUP_CITY.get(loc.lower(), loc) + (f" (+{more} more)" if more else "")
        jobs[jid] = posting(jid, title, loc, href if href.startswith("http") else "https://jobs.arup.com" + href, None)
    return list(jobs.values())


def fetch_arup(p, terms):
    """(The first page is kept as app/debug/arup-sample.html, in case Arup changes its page.)
    Arup's own job site (10 jobs per page, no posted dates shown). Reads page 1, 2, 3... of the list you put on
    the Watchlist (/jobs/search/<id> or /latest-jobs) until a page adds nothing new."""
    base = "https://jobs.arup.com" + (p.get("path") or "/latest-jobs")
    out, style = {}, None
    for n in range(1, 151):
        if n == 1:
            urls = [base]
        elif style:
            urls = [style.format(base=base, n=n)]
        else:
            urls = ["{base}/page{n}", "{base}?page={n}"]  # find out which page style this list uses
        new = []
        for pattern in urls:
            url = pattern.format(base=base, n=n) if "{" in pattern else pattern
            r = hget(url)
            if n > 1 and r.status_code >= 400:
                continue
            r.raise_for_status()
            posts = parse_arup(r.text)
            if n == 1:
                try:
                    DEBUG_DIR.mkdir(exist_ok=True)
                    (DEBUG_DIR / "arup-sample.html").write_text(r.text)
                except Exception:
                    pass
            if n == 1 and not posts:
                _save_debug("arup", r.text)
                return []
            new = [j for j in posts if j["id"] not in out]
            if new:
                if n == 2:
                    style = pattern
                break
        if not new:
            break
        out.update({j["id"]: j for j in new})
        time.sleep(0.3)
    return list(out.values())


SOURCE = Source("Arup", fetch_arup, whole_list=True, web_page=True)
