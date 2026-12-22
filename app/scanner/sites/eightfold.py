"""Eightfold: an older and a newer (PCSX) job feed."""
from __future__ import annotations

import re
import time

import requests

from common import today
from scanner import net
from scanner.net import BOARD_SIZE, CTX, DEBUG_DIR, FETCH_NOTE, H, NotJobData, over_time, SLOWDOWN_NOTE
from scanner.parse import _ts
from scanner.source import posting, Source

PCSX_PAGES = 5        # x 10 jobs per keyword on the newer Eightfold feed
EIGHTFOLD_WALK_PAGES = 60  # x 10, newest first (Lockheed posts ~175 US jobs a day)
WALK_DELAY = 3.0      # seconds between newest-first pages: a long walk was asked to slow down at 2 s (Lockheed, Dec 3)
PCSX_DELAY = 2.0      # seconds between requests: Eightfold limits fast readers (more keywords -> more spacing)
PCSX_WAITS = (8, 20, 45)  # when asked to slow down: wait this long, then try again


def _clean_us(loc) -> str:
    """'San Diego, California, United States of America' -> 'San Diego, California';
    'USA-CA-San Diego-AA' -> 'San Diego, CA'."""
    loc = str(loc or "").strip()
    m = re.fullmatch(r"(?:USA?|United States)\s*-\s*([A-Z]{2})\s*-\s*([^-]+?)(?:\s*-\s*\w+)?", loc)
    if m:
        return f"{m.group(2).strip()}, {m.group(1)}"
    return re.sub(r",?\s*\b(?:United States of America|United States|U\.S\.A\.?|USA|US)\.?$", "", loc).strip()


def _eightfold_job(p, j):
    jid = str(j.get("id") or j.get("positionId") or "")
    locs = (j.get("standardizedLocations") or j.get("locations")
            or ([j["location"]] if j.get("location") else []))
    if isinstance(locs, str):
        locs = [locs]
    url = j.get("canonicalPositionUrl") or j.get("positionUrl") or f"/careers/job/{jid}"
    if url.startswith("/"):
        url = f"https://{p['host']}{url}"
    return posting(jid, j.get("name") or j.get("title") or j.get("posting_name"),
              "; ".join(_clean_us(l) for l in locs[:3]), url,
              _ts(j.get("postedTs") or j.get("t_create") or j.get("t_update")))


def fetch_eightfold(p, terms):
    """Eightfold has two job feeds. Companies still on the older one keep working as before; companies Eightfold has
    moved to the newer 'PCSX' feed (the old one answers 403 for them) are read from that instead.
    If both refuse, the careers page usually names the right 'domain' (e.g. lmco.com): try once more with it."""
    try:
        return _eightfold_any(p, terms)
    except (requests.HTTPError, NotJobData):
        dom = _eightfold_page_domain(p)
        if not dom or dom == p.get("domain"):
            raise
        return _eightfold_any({**p, "domain": dom}, terms)


def _eightfold_any(p, terms):
    try:
        return _eightfold_v2(p, terms)
    except requests.HTTPError as e:
        if getattr(e.response, "status_code", 0) not in (401, 403, 404):
            raise
    return _eightfold_pcsx(p, terms)


def _eightfold_page_domain(p):
    try:
        html = requests.get(f"https://{p['host']}/careers", headers=H, timeout=20).text or ""
    except Exception:
        return None
    m = re.search(r"[?&](?:amp;)?domain=([a-z0-9-]+(?:\.[a-z0-9-]+)+)", html, re.I) or \
        re.search(r'"domain"\s*:\s*"([a-z0-9-]+(?:\.[a-z0-9-]+)+)"', html, re.I)
    return m.group(1).lower() if m else None


def _eightfold_v2(p, terms):
    out = {}
    for i, term in enumerate(terms or [""]):
        if i:
            time.sleep(1.0)  # spaced out: Eightfold limits fast readers
        r = requests.get(f"https://{p['host']}/api/apply/v2/jobs", headers=H, timeout=25,
                         params={"domain": p["domain"], "start": 0, "num": 100, "query": term})
        if r.status_code in (405, 429) and out:  # asked to slow down partway: keep what was read
            FETCH_NOTE["Eightfold"] = "(Eightfold asked to slow down partway; some keyword searches skipped)"
            break
        r.raise_for_status()
        data = r.json()
        if not term and data.get("count"):
            BOARD_SIZE["Eightfold"] = int(data["count"])
        for j in data.get("positions") or []:
            job = _eightfold_job(p, j)
            out.setdefault(job["id"], job)
    return list(out.values())


def _pcsx_get(p, params):
    hdr = {**H, "Accept": "application/json"}
    r = requests.get(f"https://{p['host']}/api/pcsx/search", params=params, headers=hdr, timeout=25)
    for wait in PCSX_WAITS:
        if r.status_code not in (405, 429):
            break
        time.sleep(wait)  # asked to slow down: pause, then try the same page again
        r = requests.get(f"https://{p['host']}/api/pcsx/search", params=params, headers=hdr, timeout=25)
    return r


def _date_order(dates) -> float:
    """Share of neighbouring postings that are newest-first (1.0 = fully in date order)."""
    pairs = list(zip(dates, dates[1:]))
    return sum(a >= b for a, b in pairs) / len(pairs) if pairs else 1.0


def _eightfold_newest(p):
    """The whole board newest-first (sort_by=timestamp), back to your scan window: a few pages instead of a search per
    keyword. Returns None if this site doesn't sort by date (then keyword searches are used).
    Mostly in date order (a few reposted jobs out of place, as Lockheed's since late Nov) still counts: it then reads
    one more old page before stopping."""
    out, old_pages, last, need_old = {}, 0, None, 2
    for page in range(EIGHTFOLD_WALK_PAGES):
        params = {"domain": p["domain"], "query": "", "location": "United States" if net.US_ONLY else "",
                  "start": page * 10, "sort_by": "timestamp"}
        r = _pcsx_get(p, params)
        if r.status_code in (405, 429):
            if not out:
                return None
            FETCH_NOTE["Eightfold"] = SLOWDOWN_NOTE
            break
        r.raise_for_status()
        data = (r.json() or {}).get("data") or {}
        if page == 0 and data.get("count"):
            BOARD_SIZE["Eightfold"] = int(data["count"])
        rows = data.get("positions") or []
        jobs = [_eightfold_job(p, j) for j in rows]
        dates = [j["posted"] for j in jobs if j.get("posted")]
        if page == 0:
            order = _date_order(dates)
            try:  # what the site sent, to check the date order (app/debug, replaced each scan)
                (DEBUG_DIR / f"{CTX.debug_tag or 'eightfold'}-order.txt").write_text(
                    f"{today()}  {len(rows)} rows, {len(dates)} dated, {order:.0%} newest-first\n"
                    + "\n".join(f"{j.get('posted')}  {j.get('title')}" for j in jobs))
            except OSError:
                pass
            if len(dates) < max(2, len(rows) // 2) or order < 0.75:
                return None  # not in date order: fall back to keyword searches
            if order < 1.0:
                need_old = 3
        for j in jobs:
            if j["id"]:
                out.setdefault(j["id"], j)
        last = dates[-1] if dates else last
        old = bool(dates) and all((today() - d).days > CTX.window_days for d in dates)
        old_pages = old_pages + 1 if old else 0
        if len(rows) < 10 or old_pages >= need_old:
            break
        if over_time("Eightfold"):
            break
        time.sleep(WALK_DELAY)
    else:
        FETCH_NOTE["Eightfold"] = f"(read the newest {EIGHTFOLD_WALK_PAGES * 10}; older ones in the window skipped)"
    return list(out.values())


def _eightfold_pcsx(p, terms):
    """Newer feed, 10 jobs a page: read newest-first when the site allows it; otherwise searched by keyword, each
    search newest first (sort_by=timestamp), so the 5 pages read per keyword are the newest jobs, not the 50 best
    word matches of any age (United States only, unless you include Outside US)."""
    try:
        newest = _eightfold_newest(p)
    except requests.HTTPError:
        newest = None
    if newest is not None:
        return newest
    out, partial = {}, False
    hdr = {**H, "Accept": "application/json"}
    for term in [t for t in terms if t] or [""]:
        if out and over_time("Eightfold"):
            break
        for page in range(PCSX_PAGES):
            params = {"domain": p["domain"], "query": term, "location": "United States" if net.US_ONLY else "",
                      "start": page * 10, "sort_by": "timestamp"}
            r = requests.get(f"https://{p['host']}/api/pcsx/search", params=params, headers=hdr, timeout=25)
            for wait in PCSX_WAITS:
                if r.status_code not in (405, 429):
                    break
                time.sleep(wait)  # asked to slow down: pause, then try the same page again
                r = requests.get(f"https://{p['host']}/api/pcsx/search", params=params, headers=hdr, timeout=25)
            if r.status_code in (405, 429):  # still blocked: keep what was read
                partial = True
                break
            r.raise_for_status()
            data = (r.json() or {}).get("data") or {}
            if not term and data.get("count"):
                BOARD_SIZE["Eightfold"] = int(data["count"])
            rows = data.get("positions") or []
            for j in rows:
                job = _eightfold_job(p, j)
                if job["id"]:
                    out.setdefault(job["id"], job)
            time.sleep(PCSX_DELAY)
            if len(rows) < 10 or (page + 1) * 10 >= int(data.get("count") or 0):
                break
        if partial:
            break
    if partial:
        if not out:
            raise NotJobData("Eightfold asked to slow down")
        FETCH_NOTE["Eightfold"] = "(Eightfold asked to slow down partway; some keyword searches skipped)"
    return list(out.values())


# it slows down readers that ask too fast, so its companies take turns
SOURCE = Source("Eightfold", fetch_eightfold, at_once=1)
