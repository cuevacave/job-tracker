"""Check Jobs: scans the companies on your Watchlist tab for NEW postings that match you.

How it works
  1. Each Watchlist row has a careers link. The watcher works out which hiring system the company uses
     (Workday, Greenhouse, Lever, Ashby, SmartRecruiters, Eightfold, SuccessFactors, Phenom, iCIMS, Oracle, Paylocity, BambooHR, Rippling, Breezy, plus Apple, Google and Arup). If the link is a plain company page,
     it looks inside that page for a link to one of those systems.
  2. It reads the company's job list from that system's public job feed (the same data their careers
     site shows), searching for your watch keywords where the system supports search.
  3. It keeps postings that: have a watch keyword in the title, have none of your skip words, are in a
     location you'd consider (Home / your Areas / your Region / Remote), and are new since the last run.
  4. New ones go on the New Matches tab (newest first). At the end you can type numbers to add some to
     the tracker right away (the normal Add Job flow), or mark them Add / Dismiss in Excel for later.
No AI is used here, so a run is quick. Full scoring happens when you add a job.

This file is the Check Jobs menu. The scan itself is in scanner/ (run.py, and one file per hiring system in
scanner/sites/); the names other parts of the app and the check tools use are passed on from here.
"""
from __future__ import annotations

import datetime as dt
import re
import sys

import geo  # noqa: F401 - Site Check uses watcher.geo
import posting_days
from common import Tracker, num, to_date, today
# passed on to the rest of the app (review, auto_scan, linkcheck, posting_days, upgrade, Site Check, Coverage Check)
from scanner.detect import detect, discover, page_system  # noqa: F401
from scanner.filters import is_active, parse_keywords, title_ok  # noqa: F401
from scanner.net import BOARD_SIZE, CTX, DEBUG_DIR, FETCH_NOTE, H, ORDER, WALK_INFO, site_get  # noqa: F401
from scanner.new_matches import add_marked, fill_columns, fit_of, nm_order, recheck_matches  # noqa: F401
from scanner.parse import _json_blobs, _walk  # noqa: F401
from scanner.postings import (SITE_DEADLINES, check_requirements, deadline_of, register_eightfold_domains,  # noqa: F401
                              short_window_note)
from scanner.records import DESC_CACHE, STATE_PATH, _load_desc_cache, load_state, save_state, unfinished_today  # noqa: F401
from scanner.run import SEARCH_TERMS_MAX, first_days, run, window_for  # noqa: F401
from scanner.sites import FETCH  # noqa: F401
from scanner.sites.apple import parse_apple  # noqa: F401
from scanner.sites.eightfold import _eightfold_page_domain  # noqa: F401
from scanner.sites.google import parse_google  # noqa: F401
from scanner.sites.workday import fetch_workday, wd_post, workday_posted  # noqa: F401


def priority_report(wl, s):
    """{priority: count} plus warning lines for groups getting close to the scan window."""
    import sheets
    cap, warn = int(num(s.get("watch_days"), 14)), int(num(s.get("watch_warn"), 10))
    groups = {}
    for w in wl:
        if is_active(w):
            groups.setdefault(sheets.priority_of(w), []).append(w)
    lines = []
    for p in sorted(groups):
        dates = [to_date(w.get("checked")) for w in groups[p]]
        dates = [d for d in dates if isinstance(d, dt.date)]
        if not dates:
            continue
        days = (today() - min(dates)).days
        if days + 2 > cap:
            lines.append(f"  ! Priority {p} last scanned {days} days ago - longer than the {cap}-day scan window, so "
                         f"some postings in the gap will be missed. Scan it today.")
        elif days >= warn:
            lines.append(f"  ! Priority {p} last scanned {days} days ago - scan it within {cap - 2 - days} day(s) "
                         f"or older postings will be skipped.")
    return {p: len(v) for p, v in sorted(groups.items())}, lines


def scan(tr, ai, priorities=None, area=None, deep=None):
    shown = run(tr, priorities=priorities, area=area, deep=deep)
    import linkcheck
    try:  # once a week: are your saved jobs still open? Every other day: the top of your apply order
        top = int(num(tr.s.get("linkcheck_top"), 15))
        if linkcheck.due():
            linkcheck.expire_closed(tr)
        elif top > 0:
            linkcheck.expire_closed(tr, limit=top)
    except Exception as e:
        print(f"\n  (Skipped the open-posting check: {type(e).__name__})")
    tr.save()
    found = [r for r in shown if not r.get("filtered")]  # real matches only; they come first on the tab too
    n_grey = len(shown) - len(found)
    print("\n  " + "-" * 50)
    if not found:
        print("  No new matching jobs since the last check."
              + (f" ({n_grey} filtered, greyed on New Matches)" if n_grey else ""))
        return
    print(f"  {len(found)} new matching job(s) (also on the New Matches tab):\n")
    for i, r in enumerate(found[:40], 1):
        if r.get("posted"):
            ago = (today() - r["posted"]).days
            posted = f"posted {r['posted']:%b %d} ({'today' if ago <= 0 else f'{ago}d ago'})"
        else:
            posted = "posted ?"
        print(f"  {i:>2}. {r['company'][:18]:18} {r['title'][:46]:46} {str(r['area'] or r['location'])[:26]:26} {posted}")
        if r.get("requirements") and not str(r["requirements"]).startswith(("years not stated", "not checked")):
            print(f"      {r['requirements']}" + (f" · {r['pay']}" if r.get("pay") else ""))
        elif r.get("pay"):
            print(f"      {r['pay']}")
    if len(found) > 40:
        print(f"  ...and {len(found) - 40} more on the New Matches tab.")
    if n_grey:
        print(f"  +{n_grey} filtered (greyed on New Matches, with the reason)")
    note = short_window_note(found, tr.s)
    if note:
        print(f"  ! {note}")
    try:
        ans = input("\n  Type numbers to add now (e.g. 1 3 4), or press Enter to finish\n"
                    "  (or mark Action = Add in Excel and choose 'a' next time): ").strip()
    except EOFError:
        ans = ""
    picks = [int(x) for x in re.findall(r"\d+", ans) if 1 <= int(x) <= min(40, len(found))]
    if not picks:
        return
    import sheets
    from common import AI
    rows = sheets.read_new_matches(tr.wb)
    keys = {found[i - 1]["key"] for i in picks}
    for r in rows:
        if r.get("key") in keys:
            r["action"] = "Add"
    sheets.write_new_matches(tr.wb, rows, n_new=len(found))
    add_marked(tr)


def main():
    import sheets
    from common import AI
    from common import APP_VERSION
    print("=" * 60 + f"\n  CHECK JOBS (Watchlist)          Job Tracker update {APP_VERSION}\n" + "=" * 60)
    tr = Tracker()
    marked = [r for r in sheets.read_new_matches(tr.wb) if str(r.get("action") or "").strip().lower() == "add"]
    print("  s = scan for new jobs (quick, no AI)")
    print(f"  a = add the {len(marked)} job(s) marked 'Add' on New Matches (no questions; about 5-10 s each)"
          if marked else "  a = add jobs marked 'Add' on New Matches (none marked right now)")
    print("  b = both: add marked jobs, then scan")
    print("  d = deep scan one company: every open matching job, however old (e.g. after adding a big company)")
    print("  r = recheck the New Matches rows you haven't added or dismissed, with your current settings")
    print("  x = check now whether your saved jobs are still open (otherwise runs weekly after a scan)")
    try:
        choice = (input("  Choose (Enter = s): ").strip().lower() or "s")[:1]
    except EOFError:
        choice = "s"
    if choice == "r":
        recheck_matches(tr)
        return
    if choice == "x":
        import linkcheck
        linkcheck.expire_closed(tr)
        tr.save()
        return
    if choice == "d":
        try:
            who = input("  Which company? Type part of its Watchlist name: ").strip()
        except EOFError:
            who = ""
        if who:
            scan(tr, None, deep=who)
        return
    ai = None
    if choice in ("a", "b"):
        if not marked:
            print("  No rows on New Matches have Action = Add." + ("" if choice == "b" else ""))
        else:
            add_marked(tr)
        if choice == "a":
            return
    if choice not in ("s", "b"):
        print("  Not a choice; scanning.")
    pr = ask_priorities(tr)
    scan(tr, ai, pr, ask_area(tr))
    try:  # once a day, after everything is saved: how long do recent postings stay open?
        posting_days.check_recent()
    except Exception as e:  # noqa: BLE001
        print(f"\n  (Skipped checking how long postings stay open: {type(e).__name__})")


def ask_area(tr):
    """Optional: just one area this time (e.g. 'Boston'). Enter = all your usual locations."""
    import sheets
    names = [a.get("name") for a in (tr.geo_cfg.get("areas") or []) if a.get("name")]
    hint = ", ".join(n for n in names[:6]) + (" ..." if len(names) > 6 else "")
    try:
        ans = input(f"  Just some areas this time? Enter = all your locations, or type part of a name (several: use commas)"
                    + (f"\n  ({hint}, Remote): " if hint else ": ")).strip()
    except EOFError:
        ans = ""
    return ans or None


def ask_priorities(tr):
    import sheets
    counts, warnings = priority_report(sheets.read_watchlist(tr.wb), tr.s)
    for line in warnings:
        print(line)
    if len(counts) <= 1:
        return None  # everything is one priority: scan it all
    print("  Priorities on your Watchlist: " + " · ".join(f"{p} ({n} compan{'ies' if n != 1 else 'y'})"
                                                          for p, n in counts.items()))
    try:
        ans = input("  Scan which priority? Enter = 1, or type e.g. 2  /  1 2  /  a = all: ").strip().lower()
    except EOFError:
        ans = ""
    if ans.startswith("a"):
        return None
    picks = {int(x) for x in re.findall(r"\d+", ans)} or {1}
    return picks


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n  Stopped.")
        sys.exit(0)
