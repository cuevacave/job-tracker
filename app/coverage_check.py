"""Coverage check (reads only; changes nothing in your tracker).

For each active Workday company on your Watchlist, compares:
  A) what Check Jobs finds today: your keyword searches, first 60 results each (ranked by relevance)
  B) the company's whole board read newest-first, back to the last 14 days
and lists the recent jobs whose titles match your keywords that the keyword searches missed.
It also checks whether the board really comes back newest-first (that's what a future fix would rely on).

Writes app/debug/coverage.txt (summary) and app/debug/coverage.csv (every recent matching job, found or missed).
Usage: Coverage Check.command  (optional: python coverage_check.py medtronic abbott  -> just those companies)
"""
from __future__ import annotations

import csv
import json
import sys
import time

import sheets
import watcher
from common import Tracker, split_list, today

DAYS = 14
MAX_PAGES = 60          # 60 x 20 = 1,200 postings at most per company
DEBUG = watcher.DEBUG_DIR


def company_params(w):
    sysname, params = watcher.detect(w["url"])
    if not sysname:
        try:
            c = json.loads(w.get("feed") or "null") or {}
            sysname, params = c.get("system"), c.get("params")
        except ValueError:
            pass
    return sysname, params


def walk_board(p):
    """Every posting newest-first until a whole page is older than DAYS. Returns (jobs, pages, total, order_breaks)."""
    base = f"https://{p['host']}/wday/cxs/{p['tenant']}/{p['site']}"
    jobs, last_date, breaks, total = {}, None, 0, None
    for page in range(MAX_PAGES):
        data = watcher.wd_post(p, f"{base}/jobs", {"appliedFacets": {}, "limit": 20, "offset": page * 20,
                                                    "searchText": ""})
        if total is None:
            total = data.get("total")
        posts = data.get("jobPostings") or []
        dates = []
        for j in posts:
            d = watcher.workday_posted(j.get("postedOn"))
            path = j.get("externalPath") or ""
            if path:
                jobs.setdefault(path, {"title": j.get("title") or "", "location": j.get("locationsText") or "",
                                       "posted": d, "path": path})
            if d is not None:
                if last_date is not None and d > last_date:
                    breaks += 1  # a newer job after an older one: not sorted by date
                last_date = d
                dates.append(d)
        if len(posts) < 20:
            return jobs, page + 1, total, breaks
        if dates and all((today() - d).days > DAYS for d in dates):
            return jobs, page + 1, total, breaks
        time.sleep(0.3)
    return jobs, MAX_PAGES, total, breaks


def main():
    tr = Tracker()
    s = tr.s
    want = [a.lower() for a in sys.argv[1:]]
    terms = [t.strip("\"“”'") for t in split_list(s.get("watch_terms"))]
    lines, out_rows = [], []

    def say(x=""):
        print(x)
        lines.append(x)

    say(f"COVERAGE CHECK  {today():%b %d, %Y}   (last {DAYS} days, Workday companies)")
    say(f"Your keywords: {len(terms)}; Check Jobs searches the first {watcher.SEARCH_TERMS_MAX} on these sites.")
    say("")
    totals = [0, 0]
    for w in sheets.read_watchlist(tr.wb):
        name = str(w.get("company") or "")
        if not w.get("url") or not name:
            continue
        if want and not any(a in name.lower() for a in want):
            continue
        if not want and not watcher.is_active(w):
            continue
        sysname, params = company_params(w)
        if sysname != "Workday" or not params:
            continue
        extra, only = watcher.parse_keywords(w.get("keywords"))
        search = ([t.strip("\"“”'") for t in extra] if (only and extra)
                  else terms[:watcher.SEARCH_TERMS_MAX] + [t.strip("\"“”'") for t in extra])
        t0 = time.time()
        try:
            found = {pj["id"] for pj in watcher.fetch_workday(params, search)}
            t_kw = time.time() - t0
            board, pages, total, breaks = walk_board(params)
        except Exception as e:  # one company failing shouldn't stop the rest
            say(f"{name}: couldn't read ({type(e).__name__}); skipped")
            continue
        t_walk = time.time() - t0 - t_kw
        recent = [j for j in board.values() if j["posted"] is not None and (today() - j["posted"]).days <= DAYS]
        match = [j for j in recent if watcher.title_ok(j["title"], s, extra, only)[0]]
        missed = [j for j in match if j["path"] not in found]
        totals[0] += len(match)
        totals[1] += len(missed)
        order = "newest-first: yes" if breaks == 0 else f"newest-first: NO ({breaks} out-of-order)"
        say(f"{name}: board {total or '?'} jobs, {len(recent)} posted in {DAYS} days ({pages} pages, {t_walk:.0f}s; "
            f"keyword searches {t_kw:.0f}s); {order}")
        say(f"    title matches in {DAYS} days: {len(match)}   found by keyword searches: {len(match) - len(missed)}"
            f"   MISSED: {len(missed)}")
        for j in sorted(missed, key=lambda j: j["posted"], reverse=True)[:15]:
            say(f"      - {j['title'][:70]}  ({j['location'][:30]}, posted {j['posted']:%b %d})")
        for j in match:
            link = (f"https://{params['host']}/recruiting/{params['tenant']}/{params['site']}{j['path']}"
                    if params.get("mws") else f"https://{params['host']}/{params['site']}{j['path']}")
            out_rows.append([name, j["title"], j["location"], j["posted"].isoformat(),
                             "missed" if j in missed else "found", link])
    say("")
    say(f"TOTAL: {totals[0]} recent title matches, {totals[1]} missed by keyword searches.")
    say("Note: 'matches' here means the title passes your keywords/skip words; location isn't checked.")
    DEBUG.mkdir(exist_ok=True)
    (DEBUG / "coverage.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    with open(DEBUG / "coverage.csv", "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.writer(f)
        wr.writerow(["Company", "Title", "Location", "Posted", "Keyword searches", "Link"])
        wr.writerows(out_rows)
    print("\n  Saved app/debug/coverage.txt and coverage.csv. Nothing in your tracker was changed.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n  Stopped.")
