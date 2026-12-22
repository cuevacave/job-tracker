"""Workday (myworkdayjobs.com, myworkdaysite.com)."""
from __future__ import annotations

import datetime as dt
import re
import time

import requests

from common import today
from scanner.net import _save_debug, BOARD_SIZE, CTX, FETCH_NOTE, H, NotJobData, ORDER, over_time, OVERTIME_NOTE
from scanner.source import posting, Source

WORKDAY_PAGES = 3      # x 20 results per search term
WORKDAY_WALK_PAGES = 100  # x 20: the whole board read newest-first, back to your scan window (2,000 postings at most)


def workday_posted(s):
    s = str(s or "").lower()
    if "today" in s:
        return today()
    if "yesterday" in s:
        return today() - dt.timedelta(days=1)
    m = re.search(r"(\d+)\+?\s*days?", s)
    return today() - dt.timedelta(days=int(m.group(1))) if m else None


def wd_post(p, url, body):
    """One Workday job-list request, asked for the way their own careers page asks. One retry."""
    site_url = (f"https://{p['host']}/recruiting/{p['tenant']}/{p['site']}" if p.get("mws")
                else f"https://{p['host']}/{p['site']}")
    hdr = {**H, "Accept": "application/json", "Content-Type": "application/json",
           "Origin": f"https://{p['host']}", "Referer": site_url}
    r = None
    for attempt in range(2):
        r = requests.post(url, json=body, headers=hdr, timeout=30)
        if r.status_code in (429, 503) and attempt == 0:
            time.sleep(6)
            continue
        r.raise_for_status()
        try:
            return r.json()
        except ValueError:
            if attempt == 0:
                time.sleep(4)
    _save_debug("workday", r.text if r is not None else "")
    raise NotJobData("Workday sent a web page instead of job data")


def fetch_workday(p, terms):
    """Two passes, merged: (1) the whole board newest-first, back to your scan window, so every recent job is seen
    whatever its title; (2) your keyword searches (all of them), which catch jobs a board lists out of date order.
    Some boards are two or more newest-first lists back to back (KLA, Blue Origin and BD in Dec 2026): the first
    list runs down to "Posted 30+ Days Ago", then the next starts again at "Posted Today". Stopping at the first
    old pages missed most of their new jobs. So each board is read to the end once a month (CTX.full_read), and a
    board that starts over (newer postings after a page of "30+ days" ones) is read to the end on every scan until a
    monthly check finds it in date order again. ORDER["Workday"] = "sorted" / "unsorted" reports what was seen."""
    base = f"https://{p['host']}/wday/cxs/{p['tenant']}/{p['site']}"
    out, failed = {}, 0

    def keep(posts):
        for j in posts:
            path = j.get("externalPath") or ""
            if not path or path in out:
                continue
            link = (f"https://{p['host']}/recruiting/{p['tenant']}/{p['site']}{path}" if p.get("mws")
                    else f"https://{p['host']}/{p['site']}{path}")
            out[path] = posting(path, j.get("title"), j.get("locationsText"), link,
                           workday_posted(j.get("postedOn")), detail=f"{base}{path}")

    # 1) the board, newest first, until two pages in a row are entirely older than the window (or to the end)
    old_pages, complete, seen_tail, restart, past_window = 0, False, False, False, False
    try:
        for page in range(WORKDAY_WALK_PAGES):
            data = wd_post(p, f"{base}/jobs", {"appliedFacets": {}, "limit": 20, "offset": page * 20, "searchText": ""})
            if page == 0:  # how many postings the whole board has (decides "small company" on a first scan)
                BOARD_SIZE["Workday"] = int(data.get("total") or 0) or None
            posts = data.get("jobPostings") or []
            keep(posts)
            dates = [workday_posted(j.get("postedOn")) for j in posts]
            old = bool(dates) and all(d is not None and (today() - d).days > CTX.window_days for d in dates)
            ages = [(today() - d).days for d in dates if d is not None]
            if seen_tail and any(a < 30 for a in ages):
                restart = True  # newer postings after a whole page of "30+ days" ones: not one newest-first list
                ORDER["Workday"] = "unsorted"
            seen_tail = seen_tail or (len(ages) == len(dates) > 0 and min(ages) >= 30)
            old_pages = old_pages + 1 if old else 0
            past_window = past_window or old_pages >= 2
            if len(posts) < 20:
                complete = True
                if CTX.full_read and not restart:
                    ORDER["Workday"] = "sorted"
                break
            if old_pages >= 2 and not CTX.full_read and not restart:
                complete = True
                break
            if over_time("Workday"):
                return list(out.values())
            time.sleep(0.2)
        else:  # the page limit (2,000 postings) before the end: Abbott and Hitachi Rail are bigger
            if CTX.full_read and not restart:
                ORDER["Workday"] = "sorted"  # one newest-first list as far as it was read: a normal read from now on
                complete = past_window
    except NotJobData:
        if not out:
            raise  # nothing read at all: report it
        failed += 1
    # 2) keyword searches (relevance order, first 60 results each); skipped on daily scans when step 1 already
    #    reached the end of the window (they run once a week to catch jobs a board lists out of date order)
    for term in ([] if (CTX.walk_only and complete) else [t for t in terms if t]):
        if over_time("Workday"):
            return list(out.values())
        try:
            for page in range(WORKDAY_PAGES):
                data = wd_post(p, f"{base}/jobs", {"appliedFacets": {}, "limit": 20, "offset": page * 20, "searchText": term})
                posts = data.get("jobPostings") or []
                keep(posts)
                if len(posts) < 20:
                    break
        except NotJobData:
            if not out:
                raise
            failed += 1
            break  # keep what was read
    if failed and FETCH_NOTE.get("Workday") != OVERTIME_NOTE:
        FETCH_NOTE["Workday"] = "(Workday stopped answering partway; part of the board or some keyword searches skipped)"
    return list(out.values())


def workday_location(job):
    """'3 Locations' or an unclear place -> the real list from the posting's detail feed, with the country added
    when it isn't the US (e.g. 'Caesarea' -> 'Caesarea, Israel'). Only fetched for postings that match your titles."""
    try:
        r = requests.get(job["detail"], headers={**H, "Accept": "application/json"}, timeout=25)
        info = r.json().get("jobPostingInfo") or {}
        locs = [l for l in [info.get("location")] + list(info.get("additionalLocations") or []) if l]
        country = str((info.get("country") or {}).get("descriptor") or "")
        text = "; ".join(locs) or job["location"]
        if country and not re.search(r"united states|^usa?$", country, re.I) and country.lower() not in text.lower():
            text = f"{text}, {country}"
        return text
    except Exception:
        return job["location"]


SOURCE = Source("Workday", fetch_workday, weekly_search=True, all_terms=True, checks_order=True, at_once=3,
                locate=lambda job: workday_location(job))
