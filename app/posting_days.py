"""How long each company's postings stay open.

Most companies don't post a deadline. Every scan writes down the postings it read (first seen, last seen) and notices
when one is gone, so My Job Board can show how long a company's postings usually stay open and flag the companies
that often close fast.

A posting that's missing from a scan usually hasn't closed: daily scans read the big job boards only a few days back,
and some boards aren't in date order (on Dec 18, 2026, 25 of 39 jobs "missing" from 14 days of Workday lists were still
open). So a miss counts only on sites that hand over their whole board at once. Everywhere else the job's own link
decides: after the daily scan, the links of recent jobs the scan didn't see are checked one by one (check_recent), and
the weekly check of saved jobs counts too. It takes misses on two different days, and a posting that comes back is
open again.

This only informs. It never expires, removes or reorders a job: linkcheck.expire_closed does the expiring.

The file is app/posting_days.json: {"co": {feed: {"name", "read"}}, "p": {feed: {id: {...}}}}, where a posting has
  p = posted, f = first seen, s = last seen open, m = first missing, c = 1 when closed (m is then the day it closed,
  at the latest), l = link (while it's recent), r = 1 when it comes from the older weekly link checks (rough).
Personal data: gitignored, never leaves your Mac."""
from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path

APP = Path(__file__).resolve().parent
FILE = APP / "posting_days.json"
KEEP_DAYS = 180         # postings last seen longer ago than this are dropped
FRESH_DAYS = 3          # only postings first seen this soon after being posted count: an old one already survived
RECENT_DAYS = 14        # the daily link check: jobs posted this recently...
CHECK_MAX = 300         # ...at most this many a day
NO_LINK_CHECK = ("Eightfold", "Google")  # their job pages stay up after a job closes, so a link can't tell
MIN_WATCHED, MIN_CLOSED = 10, 3          # fewer than this: not enough data yet
FAST_SHARE = 0.25       # "Often closes fast": at least this share closes within the short-window days
_MEM = {"mtime": None, "data": None}

WHOLE_BOARD = {"Greenhouse", "Lever", "Ashby", "BambooHR", "Rippling", "Breezy", "Paylocity", "Arup", "JazzHR",
               "ApplicantStack", "Daedalus"}  # one read = every open posting


def _d(v):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def empty() -> dict:
    return {"v": 1, "co": {}, "p": {}}


def load() -> dict:
    try:
        rec = json.loads(FILE.read_text(encoding="utf-8"))
        if isinstance(rec.get("co"), dict) and isinstance(rec.get("p"), dict):
            return rec
    except (OSError, ValueError, AttributeError):
        pass
    return empty()


def save(rec: dict, today=None):
    cut = ((today or dt.date.today()) - dt.timedelta(days=KEEP_DAYS)).isoformat()
    for ck in list(rec["p"]):
        rec["p"][ck] = {i: e for i, e in rec["p"][ck].items() if max(e.get("s") or "", e.get("m") or "") >= cut}
        if not rec["p"][ck]:
            del rec["p"][ck]
    tmp = FILE.with_name(f"{FILE.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(rec, separators=(",", ":")), encoding="utf-8")
    tmp.replace(FILE)


# ------------------------------------------------------------------ what a scan saw
def _missed(e: dict, day: str):
    """The posting wasn't there on this day. A miss on a second day (not seen in between) closes it."""
    if e.get("c"):
        return
    if not e.get("m"):
        e["m"] = day
    elif e["m"] < day:
        e["c"] = 1
        e.pop("l", None)


def _seen(e: dict, day: str):
    e["s"] = max(day, e.get("s") or "")
    e.pop("m", None)
    e.pop("c", None)
    e.pop("r", None)


def saw(rec: dict, feed: str, name: str, posts: list, whole=False, today=None):
    """One company's read. whole = it had every open posting, so a missing one is gone; otherwise (the newest ones,
    keyword searches, a read cut short) it only shows what's still open."""
    today = today or dt.date.today()
    day = today.isoformat()
    have = rec["p"].setdefault(feed, {})
    before = _d((rec["co"].get(feed) or {}).get("read"))
    for pj in posts:
        e = have.get(str(pj["id"]))
        posted = _d(pj.get("posted"))
        if e is None:
            e = have[str(pj["id"])] = {"f": day}
            if posted is None and whole and before and 0 < (today - before).days <= FRESH_DAYS:
                posted = today  # no dates on this board, but it wasn't there at the last read: new
            if posted:
                e["p"] = posted.isoformat()
        _seen(e, day)
        p = _d(e.get("p"))
        if p and (today - p).days <= RECENT_DAYS and pj.get("link"):
            e["l"] = pj["link"]
        else:
            e.pop("l", None)
    rec["co"][feed] = {"name": name, "read": day if whole else (rec["co"].get(feed) or {}).get("read")}
    if not whole or not posts:
        return
    ids = {str(pj["id"]) for pj in posts}
    due = [i for i, e in have.items() if not e.get("c")]  # postings this read should have had
    gone = [have[i] for i in due if i not in ids]
    if len(due) >= 4 and len(gone) > len(due) / 2:
        return  # most of a board vanishing at once is a site problem, not closed jobs
    for e in gone:
        _missed(e, day)


# ------------------------------------------------------------------ what a link check said
def link_results(rec: dict, res: dict, keys=None, today=None) -> int:
    """{link: "open" | "closed" | "unknown"} -> the record. keys = {link: job key} finds jobs too old to have their
    link kept here. Returns how many postings it told us something about."""
    from common import norm_url
    day = (today or dt.date.today()).isoformat()
    by = {norm_url(l): v for l, v in res.items() if v in ("open", "closed")}
    by_key = {k: by[norm_url(str(l))] for l, k in (keys or {}).items() if norm_url(str(l)) in by}
    n = 0
    for feed, have in rec["p"].items():
        if feed.split(":")[0] in NO_LINK_CHECK:
            continue
        for i, e in have.items():
            v = by_key.get(f"{feed}|{i}") or (by.get(norm_url(e["l"])) if e.get("l") else None)
            if v:
                n += 1
                _seen(e, day) if v == "open" else _missed(e, day)
    return n


def recent_links(rec: dict, shown: set, today=None) -> list:
    """Links of jobs you've been shown, posted in the last RECENT_DAYS, that today's scan didn't see. Looked missing
    once first (so they're confirmed), then the newest."""
    today = today or dt.date.today()
    out = []
    for feed, have in rec["p"].items():
        if feed.split(":")[0] in NO_LINK_CHECK:
            continue
        for i, e in have.items():
            p = _d(e.get("p"))
            if (e.get("l") and not e.get("c") and p and (today - p).days <= RECENT_DAYS
                    and today.isoformat() not in (e.get("s"), e.get("m")) and f"{feed}|{i}" in shown):
                out.append((not e.get("m"), -p.toordinal(), e["l"]))
    return [l for _, _, l in sorted(out)][:CHECK_MAX]


def check_recent(tr=None) -> int:
    """Once a day, after the scan: are the recent jobs the scan couldn't see still up? Changes nothing but the record.
    Returns the number of links checked."""
    import time
    import linkcheck
    import watcher
    day = dt.date.today().isoformat()
    rec = load()
    if rec.get("checked") == day:
        return 0
    links = recent_links(rec, set(watcher.load_state().get("seen") or {}))
    if links:
        t0 = time.time()
        print(f"\n  Checking whether {len(links)} recent job{'s are' if len(links) != 1 else ' is'} still posted (for how "
              f"long each company's postings stay open)...", end="", flush=True)
        res = linkcheck.check_many(links)
        link_results(rec, res)
        print(f" done ({time.time() - t0:.0f}s): {sum(v == 'closed' for v in res.values())} looked closed.")
    rec["checked"] = day
    save(rec)
    return len(links)


# ------------------------------------------------------------------ the first view, from what's already saved
def seed(rec: dict, rows: list, seen: dict, state: dict, names=None) -> int:
    """Fill the record from the jobs you've been shown and the weekly link checks already saved (once). rows = New
    Matches rows and the rows saved with your decisions; seen = watch_state.json's; state = state.json. A closing is
    rough: the weekly check finds it up to a week late, and confirms it a week later."""
    from common import norm_url
    link_seen, closing = state.get("link_seen") or {}, state.get("closing") or {}
    n = 0
    for r in rows:
        key, posted = str(r.get("key") or ""), _d(r.get("posted"))
        feed, _, jid = key.rpartition("|")
        first = _d(seen.get(key)) or _d(r.get("found"))
        if not feed or not jid or not posted or not first or jid in (rec["p"].get(feed) or {}):
            continue
        sysname = feed.split(":")[0]
        link = norm_url(str(r.get("link") or ""))
        verdict, when = (list(link_seen.get(link) or []) + [None, None])[:2]
        when = _d(when)
        e = {"p": posted.isoformat(), "f": first.isoformat(), "s": first.isoformat(), "r": 1}
        if sysname not in NO_LINK_CHECK and when and when >= first:
            if verdict == "open":
                e["s"] = when.isoformat()
            elif verdict == "gone":  # confirmed about a week after it was first found closed
                miss = max(first, when - dt.timedelta(days=7))
                e.update(m=miss.isoformat(), s=max(first, miss - dt.timedelta(days=7)).isoformat(), c=1)
            elif verdict == "closed" and _d(closing.get(link)):
                e["m"] = max(first, _d(closing[link])).isoformat()
        if r.get("link") and not e.get("c") and (dt.date.today() - posted).days <= RECENT_DAYS:
            e["l"] = str(r["link"])
        rec["p"].setdefault(feed, {})[jid] = e
        rec["co"].setdefault(feed, {"name": r.get("company"), "read": None})
        n += 1
    rec["seeded"] = dt.date.today().isoformat()
    return n


def ensure_seeded(rows: list, decisions: list) -> dict:
    """The record, filled from what's saved the first time."""
    rec = load()
    if rec.get("seeded"):
        return rec
    import common
    import watcher
    old = []
    for d in decisions:
        try:
            r = json.loads(d.get("Row") or "{}")
        except ValueError:
            continue
        if isinstance(r, dict):
            old.append({**r, "key": d.get("Key") or r.get("key"), "link": r.get("link") or d.get("Link"),
                        "posted": r.get("posted") or d.get("Posted"), "company": r.get("company") or d.get("Company")})
    seed(rec, list(rows) + old, watcher.load_state().get("seen") or {}, common.load_state())
    save(rec)
    return rec


# ------------------------------------------------------------------ the numbers
def _days_open(e: dict):
    """(days, closed?) for a posting watched from the start, or None. A closed one closed somewhere between the last
    time it was seen and the first time it was missing: the middle counts."""
    p, f, s, m = _d(e.get("p")), _d(e.get("f")), _d(e.get("s")), _d(e.get("m"))
    if not (p and f and s) or not -1 <= (f - p).days <= FRESH_DAYS:  # (-1: some sites date a job in GMT)
        return None
    if e.get("c") and m:
        return max(0, (s + dt.timedelta(days=(m - s).days // 2) - p).days), True
    return max(0, (s - p).days), False


def still_open(obs: list) -> list:
    """[(day, share still open after it)] from (days, closed?) pairs. Postings still open count for as long as they've
    been watched (Kaplan-Meier); averaging only the closed ones would make every company look fast."""
    share, out = 1.0, []
    for t in sorted({d for d, closed in obs if closed}):
        at_risk = sum(1 for d, _ in obs if d >= t)
        share *= 1 - sum(1 for d, closed in obs if closed and d == t) / at_risk
        out.append((t, share))
    return out


def summary(rec: dict, fast_days=7) -> dict:
    """{company: {"days", "more", "fast", "watched", "closed", "rough", "enough"}}. days = typical days open (half
    have closed by then), or with more = True how long at least 5 of them lasted while most stayed open; fast = share closed
    within fast_days; watched = postings closed, or followed at least that long."""
    fast_days = int(fast_days or 7)
    by, rough = {}, set()
    for feed, have in rec["p"].items():
        name = str((rec["co"].get(feed) or {}).get("name") or "").strip()
        if not name:
            continue
        for e in have.values():
            o = _days_open(e)
            if o:
                by.setdefault(name, []).append(o)
                if o[1] and e.get("r"):
                    rough.add(name)
    out = {}
    for name, obs in by.items():
        curve = still_open(obs)
        closed = sum(1 for _, c in obs if c)
        watched = sum(1 for d, c in obs if c or d >= fast_days)
        half = next((t for t, share in curve if share <= 0.5), None)
        lasted = sorted((d for d, _ in obs), reverse=True)[min(len(obs), 5) - 1]  # at least 5 were watched this long
        fast = 1 - min([share for t, share in curve if t <= fast_days], default=1.0)
        out[name] = {"days": half if half is not None else lasted, "more": half is None,
                     "fast": round(fast, 3), "watched": watched, "closed": closed, "rough": name in rough,
                     "enough": watched >= MIN_WATCHED and closed >= MIN_CLOSED}
    return out


def current(fast_days=7) -> dict:
    """summary() of the saved record, kept until the file changes. {} when there's nothing yet."""
    try:
        mt = (FILE.stat().st_mtime_ns, fast_days)
    except OSError:
        return {}
    if _MEM["mtime"] != mt:
        _MEM.update(mtime=mt, data=summary(load(), fast_days))
    return _MEM["data"]


def for_job(stats: dict, company, posted, deadline, short_days, today=None) -> dict:
    """What a job's card shows: {"open_days", "open_more", "fast": {...} or None}."""
    c = stats.get(str(company or "").strip())
    if not c or not c["enough"]:
        return {"open_days": None, "open_more": False, "fast": None}
    p, age = _d(posted), None
    if p:
        age = ((today or dt.date.today()) - p).days
    fast = None
    if short_days and short_days > 0 and not deadline and age is not None and age <= short_days \
            and c["fast"] >= FAST_SHARE:
        fast = {"share": round(c["fast"] * 100), "days": int(short_days), "watched": c["watched"], "rough": c["rough"]}
    return {"open_days": c["days"], "open_more": c["more"], "fast": fast}
