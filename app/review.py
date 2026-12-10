"""My Job Board: a local web page for deciding on New Matches, 5 jobs at a time, and working through My list (the
To Apply tab: top picks, applied, removed).

Started by My Job Board.command. Runs only on this Mac (http://127.0.0.1); nothing goes online except the job
links you click yourself. Every decision is written right away to app/decisions.csv (your history: what you added
or skipped, when, and why) and queued for the workbook; the queue is applied whenever the tracker isn't open in
Excel (with Save, Done, or when the window closes). Add uses the same step as Check Jobs > a; Skip is the tracker's
Dismiss; Interesting dismisses the job too and puts it on the Interesting tab, with its posting text saved in
app/saved_postings.
"""
from __future__ import annotations

import builtins
import csv
import datetime as dt
import html
import io
import json
import re
import signal
import sys
import threading
import time
import webbrowser
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

import common  # noqa: E402
import sheets  # noqa: E402
from apply import ApplyRules, years_number  # noqa: E402

DECISIONS = APP / "decisions.csv"
SAVED = APP / "saved_postings"
PENDING = APP / "review_pending.json"
PAGE = 5
DEC_COLS = ["Date", "Time", "Decision", "Reason", "Company", "Title", "Location", "Tier", "Years", "Fit", "Apply Group",
            "Pay", "Posted", "Link", "Key", "Row"]
SETTING_KEYS = {"apply_referral": "Apply: referral companies", "apply_top": "Apply: top companies",
                "apply_fit_min": "Apply: fit threshold", "review_watch_outs": "Review: watch-out words",
                "review_skip_reasons": "Review: skip reasons",
                "review_interest_reasons": "Review: interesting reasons",
                "review_no_relo": "Review: no-relocation wording", "review_clearance": "Review: security-clearance wording",
                "review_clear_far": "Review: clear far jobs after (days)",
                "review_clear_days": "Review: clear other jobs after (days)"}
FACETS = ("found", "tier", "prio", "grp", "yrs", "age", "role", "track", "pay", "why")
LATER = set()            # row keys put off during this session (shown last)
LOCK = threading.Lock()  # one change at a time
_VIEW = {"mtime": None}


# ------------------------------------------------------------------ files
def excel_open() -> bool:
    return common.excel_lock_path().exists()


def load_pending() -> dict:
    try:
        p = json.loads(PENDING.read_text())
    except (OSError, ValueError):
        p = {}
    p.setdefault("decisions", [])
    p.setdefault("settings", {})
    return p


def save_pending(p: dict):
    PENDING.write_text(json.dumps(p, indent=1, default=str))


def _plain(v):
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()[:10]
    return v


def log_decision(action: str, reason: str, row: dict):
    new = not DECISIONS.exists()
    now = dt.datetime.now()
    with open(DECISIONS, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        if new:
            w.writerow(DEC_COLS)
        w.writerow([now.date().isoformat(), now.strftime("%H:%M"), action, reason or "", row.get("company"),
                    row.get("title"), row.get("location"), row.get("loc_tier"), row.get("years"), row.get("fit"),
                    row.get("apply_group"), row.get("pay"), _plain(row.get("posted")), row.get("link"), row.get("key"),
                    json.dumps({k: _plain(v) for k, v in row.items()}, default=str)])


def read_decisions() -> list:
    try:
        with open(DECISIONS, newline="", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))
    except OSError:
        return []


# ------------------------------------------------------------------ clearing jobs left undecided
CLEARED = APP / "autoclear.json"  # the day clearing started, and what each scan cleared (the board's note)
CLEAR_WHY = "No decision after"   # start of the Skip reason: how the Skipped tab tells these from yours
KEEP_DAYS = 30                    # scans take undecided jobs off New Matches after this many days (watcher.run)


def _clear_state() -> dict:
    try:
        st = json.loads(CLEARED.read_text())
    except (OSError, ValueError):
        st = {}
    st.setdefault("log", [])
    return st


def clear_days(s: dict) -> tuple:
    """(days for Tier 4, days for everything else); 0 = never. Blank or unreadable = 5 and 20."""
    out = []
    for key, default in (("review_clear_far", 5), ("review_clear_days", 20)):
        try:
            out.append(max(0, int(float(str(s.get(key)).strip()))))
        except (TypeError, ValueError):
            out.append(default)
    return tuple(out)


def auto_clear(rows: list, s: dict, rules, also=(), today=None) -> int:
    """Move jobs left undecided on New Matches to Skipped, reason 'No decision after N days', a whole card at a
    time (same company and title = one card, as on the board): Tier 4 after review_clear_far days (5), the rest
    after review_clear_days (20); referral companies and unclear places always get the longer limit; 0 = never.
    Days count from the day the job was found, or from the day clearing first ran for jobs already on the board
    then (so nothing you haven't seen goes at once). Jobs leaving the board anyway (found over 30 days ago) go to
    Skipped too, so nothing vanishes unseen. Cleared rows are marked Dismiss (the scan then drops them, as it does
    jobs you skip) and logged like your own skips, so Bring back works. also = rows found by this scan: a card that
    just got a new location isn't cleared. Jobs decided on the board but not saved yet are left alone.
    Returns the number of cards cleared."""
    today = today or dt.date.today()
    st = _clear_state()
    try:
        since = dt.date.fromisoformat(str(st.get("since"))[:10])
    except ValueError:
        since = today
        st["since"] = today.isoformat()
    far, rest = clear_days(s)
    pend = {d["key"] for d in load_pending()["decisions"]}
    live = [r for r in rows if not str(r.get("action") or "").strip() and not r.get("filtered") and r.get("title")
            and r.get("key") not in pend]
    ids = {id(r) for r in live}
    groups = {}
    for r in live + [r for r in also if not r.get("filtered") and r.get("title")]:
        groups.setdefault((str(r.get("company")).lower(), _norm_title(r.get("title"))), []).append(r)

    def clear(r, why):
        log_decision("Skip", why, dict(r, apply_group=rules.group(r.get("company"), r.get("link"))))
        r["action"] = "Dismiss"

    n = 0
    for g in groups.values():
        fd = max((d for d in (_found(r) for r in g) if d), default=None)
        if fd is None:
            continue
        tiers = [r.get("loc_tier") for r in g if isinstance(r.get("loc_tier"), (int, float))]
        far_away = bool(tiers) and min(tiers) >= 4 and rules.group(g[0].get("company"), g[0].get("link")) != "Referral"
        limit = far if far_away else rest
        if limit and (today - max(fd, since)).days > limit:
            why = f"{CLEAR_WHY} {limit} days"
        elif (today - fd).days > KEEP_DAYS:
            why = f"{CLEAR_WHY} {KEEP_DAYS} days"
        else:
            continue
        for r in g:
            if id(r) in ids:
                clear(r, why)
        n += 1
    for r in live:  # one place of a card found over 30 days ago: the scan drops that row, so log it too
        fd = _found(r)
        if not r.get("action") and fd and (today - fd).days > KEEP_DAYS:
            clear(r, f"{CLEAR_WHY} {KEEP_DAYS} days")
            n += 1
    if n:
        st["log"] = (st["log"] + [{"stamp": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "n": n}])[-30:]
    CLEARED.write_text(json.dumps(st, indent=1))
    return n


def recent_clears(days: int = 14) -> list:
    """What clearing moved to Skipped lately: [{'stamp': 'YYYY-MM-DD HH:MM', 'n': cards}], oldest first."""
    cut = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    return [x for x in _clear_state()["log"] if str(x.get("stamp")) >= cut]


# ------------------------------------------------------------------ what's on New Matches
def view():
    """Settings, apply rules and New Matches rows, re-read whenever the workbook changes."""
    mt = common.WB_PATH.stat().st_mtime
    if _VIEW.get("mtime") != mt:
        import openpyxl
        wb = openpyxl.load_workbook(common.WB_PATH)
        s = common.read_settings(wb)
        jobs = [j for name in common.JOB_TABS if name in wb.sheetnames for j in common.read_tab(wb[name])]
        _VIEW.update(mtime=mt, s=s, wl=sheets.read_watchlist(wb), rows=sheets.read_new_matches(wb), jobs=jobs)
    s = dict(_VIEW["s"])
    s.update(load_pending()["settings"])  # edits not in the workbook yet
    return s, ApplyRules(s, _VIEW["wl"]), _VIEW["rows"]


def _cache():
    import watcher
    return watcher._load_desc_cache()


def _norm_title(t):
    return re.sub(r"\W+", " ", str(t or "").lower()).strip()


def _days_ago(d):
    d = d if isinstance(d, dt.date) else None
    if isinstance(d, dt.datetime):
        d = d.date()
    return (dt.date.today() - d).days if d else None


def _watch_hits(text: str, words: list) -> list:
    out = []
    for w in words:
        if re.search(r"(?<![\w])" + re.escape(w) + r"(?![\w])", text, re.I):
            out.append(w)
    return out


FLAG_SETTINGS = (("review_no_relo", "no relocation help"), ("review_clearance", "security clearance"))


def job_flags(desc: str, s: dict) -> list:
    """[(label, the sentence that says it)]: 'no relocation help', 'security clearance'. Labels only, never a filter."""
    out = []
    for key, label in FLAG_SETTINGS:
        for w in [x.strip() for x in str(s.get(key) or "").split(",") if x.strip()]:
            m = re.search(r"(?<![\w])" + re.escape(w) + r"(?![\w])", desc or "", re.I)
            if m:
                a = max((desc.rfind(c, 0, m.start()) for c in ".\n"), default=-1) + 1
                e = min([x for x in (desc.find(c, m.end()) for c in ".\n") if x != -1] or [len(desc)])
                out.append((label, desc[a:e + 1].strip()[:300]))
                break
    return out


def _found(r):
    d = common.to_date(r.get("found"))
    if isinstance(d, str):
        try:
            d = dt.date.fromisoformat(d[:10])
        except ValueError:
            d = None
    return d.date() if isinstance(d, dt.datetime) else d


def track_key(track) -> str:
    """'eng' for Engineering (or not set), 'adj' for Other engineering / adjacent (and any other track you typed)."""
    t = str(track or "").strip()
    return "eng" if not t or t.lower() == "engineering" else "adj"


def years_of(r: dict, key: str = "years"):
    """Years a job asks, as a number (None = not stated)."""
    y = r.get(key)
    return y if isinstance(y, (int, float)) and not isinstance(y, bool) else years_number(y)


def card_attrs(g: list, latest=None) -> dict:
    """What the filters look at, for one card (its best row; Tier = its best location). latest = the day the
    newest jobs on the board were found (the latest scan that found any)."""
    first = g[0]
    fd = max((d for d in (_found(r) for r in g) if d), default=None)
    found = ("none" if fd is None else "latest" if latest and fd >= latest
             else "7" if (dt.date.today() - fd).days <= 7 else "old")
    tiers = [r.get("loc_tier") for r in g if isinstance(r.get("loc_tier"), (int, float))]
    y = first.get("years")
    y = years_number(y) if not isinstance(y, (int, float)) else y
    posted = common.to_date(first.get("posted"))
    if isinstance(posted, str):
        try:
            posted = dt.date.fromisoformat(posted[:10])
        except ValueError:
            posted = None
    ago = _days_ago(posted)
    pr = first.get("co_priority")
    try:
        pr = str(int(float(pr)))
    except (TypeError, ValueError):
        pr = "-"
    return {"found": found, "tier": str(int(min(tiers))) if tiers else "u", "prio": pr, "grp": first.get("apply_group") or "Other",
            "yrs": "none" if y is None else ("0-2" if y <= 2 else "3+"),
            "age": "none" if ago is None else ("7" if ago <= 7 else "14" if ago <= 14 else "old"),
            "role": first.get("role_type") or "Other", "pay": "listed" if first.get("pay") else "none",
            "track": track_key(first.get("track")),
            "why": "cleared" if str(first.get("_reason") or "").startswith(CLEAR_WHY) else "me"}


def _matches(a: dict, f: dict, skip=None) -> bool:
    for k in FACETS:
        if k != skip and f.get(k) and a[k] not in f[k]:
            return False
    return True


def apply_filters(groups: list, f: dict):
    """(cards that pass, counts per filter value). Each count assumes your other filters, like a shop's filters do."""
    f = f or {}
    q = str(f.get("q") or "").strip().lower()
    if q:
        groups = [g for g in groups if q in f"{g[0].get('company')} {g[0].get('title')} {g[0].get('_reason') or ''} "
                                           f"{' '.join(str(r.get('location')) for r in g)}".lower()]
    latest = max((d for g in groups for d in (_found(r) for r in g) if d), default=None)
    attrs = [card_attrs(g, latest) for g in groups]
    counts = {k: {} for k in FACETS}
    for a in attrs:
        for k in FACETS:
            if _matches(a, f, skip=k):
                counts[k][a[k]] = counts[k].get(a[k], 0) + 1
    keep = [g for g, a in zip(groups, attrs) if _matches(a, f)]
    return keep, counts


def cards(show: str, f: dict = None, sort: str = "new"):
    """Jobs grouped into cards (same company and title in several places = one card), in the apply order, with your
    filters applied. Returns (settings, cards, filter counts)."""
    import watcher
    s, rules, rows = view()
    pend = {d["key"]: d["action"] for d in load_pending()["decisions"]}
    cache = _cache()
    if show in ("skipped", "interesting"):
        want = "Skip" if show == "skipped" else "Interesting"
        latest = {}
        for d in read_decisions():
            if d["Decision"] != "Later":
                latest[d["Key"]] = d
        live = {r.get("key"): r for r in rows}
        rows = []
        for k, d in latest.items():
            if d["Decision"] != want or pend.get(k) == "Restore":
                continue
            r = live.get(k)
            if r is None:
                try:
                    r = json.loads(d.get("Row") or "{}")
                except ValueError:
                    continue
            r = dict(r)
            r["_reason"] = d.get("Reason")
            r["_when"] = d.get("Date")
            rows.append(r)
    else:
        want_grey = show == "greyed"
        rows = [r for r in rows if not str(r.get("action") or "").strip() and r.get("key") not in pend
                and bool(r.get("filtered")) == want_grey and r.get("title")]
    for r in rows:
        if r.get("fit") in (None, ""):
            desc = (cache.get(r.get("link")) or {}).get("t")
            r["fit"] = watcher.fit_of(r.get("title"), desc, s) if desc else None
        if r.get("years") in (None, ""):
            y = years_number(r.get("requirements"))
            r["years"] = int(y) if y is not None else None
        r["apply_group"] = rules.group(r.get("company"), r.get("link"))
    groups = {}
    for r in rows:
        groups.setdefault((str(r.get("company")).lower(), _norm_title(r.get("title"))), []).append(r)
    out = []
    for g in groups.values():
        g.sort(key=rules.row_key)
        later = all(r.get("key") in LATER for r in g)
        k = rules.row_key(g[0])
        if sort == "new":  # newest found first, then newest posted, then your apply order
            fd = max((d for d in (_found(r) for r in g) if d), default=None)
            pd = common.to_date(g[0].get("posted"))
            pd = pd if isinstance(pd, (dt.date, dt.datetime)) else None
            k = (-(fd.toordinal() if fd else 0), -(pd.toordinal() if pd else 0), k)
        elif sort == "years":  # fewest years asked first (not stated after), then newest found, then your apply order
            y = years_of(g[0])
            fd = max((d for d in (_found(r) for r in g) if d), default=None)
            k = (y is None, y or 0, -(fd.toordinal() if fd else 0), k)
        out.append((later, k, g))
    out.sort(key=lambda x: (x[0], x[1]))
    keep, counts = apply_filters([g for _, _, g in out], f)
    return s, keep, counts


def card_json(g: list, s: dict) -> dict:
    import scoring
    cache = _cache()
    first = g[0]
    desc = (cache.get(first.get("link")) or {}).get("t") or ""
    words = [w.strip() for w in str(s.get("review_watch_outs") or "").split(",") if w.strip()]
    notes = ""
    if desc:
        try:
            notes = scoring.fit({"title": first.get("title"), "description": desc}, s, None)[1]
        except Exception:
            notes = ""
    posted = common.to_date(first.get("posted"))
    if isinstance(posted, str):
        try:
            posted = dt.date.fromisoformat(posted[:10])
        except ValueError:
            posted = None
    return {
        "company": first.get("company"), "title": first.get("title"), "group": first.get("apply_group"),
        "years": first.get("years"), "fit": first.get("fit"), "fit_notes": notes, "pay": first.get("pay"),
        "requirements": first.get("requirements"), "filtered": first.get("filtered"),
        "posted": posted.isoformat() if isinstance(posted, dt.date) else None, "ago": _days_ago(posted),
        "track": common.track_label(first.get("track")), "role": first.get("role_type"),
        "watch": _watch_hits(f"{first.get('title')}\n{desc}", words),
        "flags": [f[0] for f in job_flags(desc, s)], "flag_tips": [f[1] for f in job_flags(desc, s)],
        "description": desc, "reason": first.get("_reason"), "when": first.get("_when"),
        "tier": card_attrs(g)["tier"], "prio": first.get("co_priority"),
        "found": (lambda d: d.isoformat() if d else None)(max((d for d in (_found(r) for r in g) if d), default=None)),
        "rows": [{"key": r.get("key"), "location": r.get("location"), "area": r.get("area"), "tier": r.get("loc_tier"),
                  "link": r.get("link"), "pay": r.get("pay"), "years": r.get("years")} for r in g],
    }


# ------------------------------------------------------------------ My list (the To Apply and Applied tabs)
LIST_FACETS = ("tier", "grp", "role", "track")
LIST_ACTIONS = {"star": ("star", "Top pick"), "unstar": ("star", "Not a top pick"), "applied": ("status", "Applied"),
                "unapply": ("status", "Not applied"), "remove": ("status", "Not interested"),
                "closed": ("status", "Job closed")}


def _list_pending() -> dict:
    return {d["key"]: d for d in load_pending()["decisions"] if str(d.get("key", "")).startswith("job:")}


def _overlay(j: dict, pend: dict) -> dict:
    """A job as it will be once your unsaved My list changes are written."""
    j = dict(j)
    for kind in ("star", "status"):
        d = pend.get(f"job:{j.get('id')}:{kind}")
        if d:
            change_job(j, d["action"])
    if common.is_starred(j):
        j["fit_score"] = 10
    return j


def change_job(j: dict, action: str):
    """One My list change, on a job dict (the board's view, or the tracker's job when saving)."""
    today = dt.date.today()
    if action == "Top pick":
        common.set_star(j)
    elif action == "Not a top pick":
        common.set_star(j, False)
    elif action == "Applied":
        j["applied"], j["status"] = "Yes", "Applied"
        j["date_applied"] = j.get("date_applied") or today
        if str(j.get("next_action") or "").lower().startswith(("apply", "follow up", "add resume")):
            j["next_action"] = None
    elif action == "Not applied":
        j["applied"], j["status"], j["date_applied"] = "No", "Saved", None
    elif action in ("Not interested", "Job closed"):
        j["status"] = "Skipped" if action == "Not interested" else "Expired"
        j["notes"] = (str(j.get("notes") or "") + f" [{action}, marked on My Job Board {today:%m/%d}]").strip()
    else:
        return
    j["last_update"] = today


def _job_attrs(j: dict, rules) -> dict:
    t = j.get("loc_tier")
    return {"tier": str(int(t)) if isinstance(t, (int, float)) else "u",
            "grp": rules.group(j.get("company"), j.get("link")), "role": j.get("role_type") or "Other",
            "track": track_key(j.get("track"))}


LIST_SORTS = ("fit", "referral", "added", "years")


def _norm(x) -> str:
    return re.sub(r"[^a-z0-9]+", "", re.sub(r"\(referral\)", "", str(x or ""), flags=re.I).lower())


def list_jobs(which: str, f: dict, sort: str = "fit") -> tuple:
    """(jobs on My list, or applied jobs newest first; filter counts; totals). sort: 'fit' = the apply order (top
    picks, then Fit; the same as jobs.csv's Apply Rank); 'referral' = referral companies first, then the rest, each in
    the apply order; 'added' = last added first."""
    s, rules, _ = view()
    pend = _list_pending()
    jobs = [_overlay(j, pend) for j in _VIEW["jobs"]]
    totals = {"todo": sum(common.tab_for(j) == "To Apply" for j in jobs),
              "applied": sum(common.tab_for(j) == "Applied" for j in jobs)}
    jobs = [j for j in jobs if common.tab_for(j) == ("Applied" if which == "applied" else "To Apply")]
    q = str(f.get("q") or "").strip().lower()
    if q:
        jobs = [j for j in jobs if q in f"{j.get('company')} {j.get('title')} {j.get('location')} {j.get('notes')}".lower()]
    if which == "applied":
        jobs.sort(key=lambda j: str(common.to_date(j.get("date_applied")) or ""), reverse=True)
    elif sort == "added":
        jobs.sort(key=lambda j: (str(common.to_date(j.get("date_added")) or ""), num_id(j)), reverse=True)
    elif sort == "referral":
        jobs.sort(key=lambda j: (0 if rules.group(j.get("company"), j.get("link")) == "Referral" else 1,
                                 rules.job_key(j)))
    elif sort == "years":  # fewest years asked first (not stated after), each step in the apply order
        jobs.sort(key=lambda j: (years_of(j, "years_req") is None, years_of(j, "years_req") or 0, rules.job_key(j)))
    else:
        jobs.sort(key=rules.job_key)
    attrs = [_job_attrs(j, rules) for j in jobs]
    counts = {k: {} for k in LIST_FACETS}
    ok = lambda a, skip=None: all(k == skip or not f.get(k) or a[k] in f[k] for k in LIST_FACETS)  # noqa: E731
    for a in attrs:
        for k in LIST_FACETS:
            if ok(a, k):
                counts[k][a[k]] = counts[k].get(a[k], 0) + 1
    return [j for j, a in zip(jobs, attrs) if ok(a)], counts, totals, rules


def num_id(j) -> int:
    try:
        return int(j.get("id"))
    except (TypeError, ValueError):
        return 0


def _same_title_applied() -> dict:
    """(company, title) -> id of a job you applied to: flags a different posting of a job you already applied to."""
    out = {}
    for j in _VIEW["jobs"]:
        if common.tab_for(j) == "Applied":
            out.setdefault((_norm(j.get("company")), _norm(j.get("title"))), j.get("id"))
    return out


def _iso(d):
    d = common.to_date(d)
    return d.isoformat()[:10] if isinstance(d, (dt.date, dt.datetime)) else (str(d)[:10] if d else None)


def job_json(j: dict, rules, lc_state, full: bool) -> dict:
    posted = common.to_date(j.get("posted") or j.get("date_added"))
    posted = posted.date() if isinstance(posted, dt.datetime) else posted if isinstance(posted, dt.date) else None
    fn = str(j.get("fit_notes") or "")
    for pre in (common.STAR_NOTE,) + common.OLD_STAR_NOTES:
        if fn.startswith(pre):
            fn = fn[len(pre):]
    try:
        import linkcheck
        lc = linkcheck.link_label(j.get("link"), lc_state)
    except Exception:
        lc = ""
    out = {"id": j.get("id"), "company": j.get("company"), "title": j.get("title"), "top": common.is_starred(j),
           "fit": j.get("fit_score"), "fit_notes": fn, "location": j.get("location"),
           "tier": _job_attrs(j, rules)["tier"], "group": _job_attrs(j, rules)["grp"], "role": j.get("role_type"),
           "pay": common.fmt_pay(j.get("pay_min"), j.get("pay_max"), j.get("pay_unit")) if j.get("pay_min") else None,
           "posted": posted.isoformat() if posted else None, "ago": _days_ago(posted), "deadline": _iso(j.get("deadline")),
           "years": j.get("years_req"), "link": j.get("link"), "link_check": lc, "status": j.get("status"),
           "applied": _iso(j.get("date_applied")), "added": _iso(j.get("date_added")),
           "resume": bool(j.get("resume")) and j.get("applied") != "Yes",
           "same_as": None if j.get("applied") == "Yes" else
           (_same_title_applied().get((_norm(j.get("company")), _norm(j.get("title")))) or None),
           "notes": re.sub(r"^\s*\u2605\s*", "", str(j.get("notes") or "")).strip(),
           "labels": [list(f) for f in job_flags(str(j.get("description") or ""), _VIEW.get("s") or {})]}
    if full:
        out["description"] = str(j.get("description") or "")
    return out


def posting_text(jid) -> str:
    """The job's posting with a short header, for pasting into an AI chat to tailor a resume."""
    view()
    j = next((x for x in _VIEW["jobs"] if str(x.get("id")) == str(jid)), None)
    if j is None:
        return ""
    import add_job
    return add_job.posting_header(j, j.get("link") or "") + str(j.get("description") or "(The posting text wasn't "
                                                                                       "saved. Open the link.)")


def list_act(body: dict) -> dict:
    """A My list button: top pick on/off, applied / not applied, not interested, job closed, or undo. Recorded like
    the other decisions and written to the workbook with Save."""
    jid, a = str(body.get("id") or ""), body.get("action")
    view()
    j = next((x for x in _VIEW["jobs"] if str(x.get("id")) == jid), None)
    if j is None:
        return {**status(), "error": "That job isn't in the workbook any more (saved elsewhere?). Reload the page."}
    with LOCK:
        p = load_pending()
        if a == "undo":
            kind = body.get("kind") or "status"
            p["decisions"] = [d for d in p["decisions"] if d["key"] != f"job:{jid}:{kind}"]
            save_pending(p)
            return status()
        if a not in LIST_ACTIONS:
            return {**status(), "error": "unknown action"}
        kind, action = LIST_ACTIONS[a]
        key = f"job:{jid}:{kind}"
        p["decisions"] = [d for d in p["decisions"] if d["key"] != key]
        before = dict(j)
        after = dict(j)
        change_job(after, action)
        same = (common.is_starred(before) == common.is_starred(after)) if kind == "star" else \
            (common.tab_for(before) == common.tab_for(after) and before.get("status") == after.get("status"))
        if not same:  # pressing a button twice back to where the workbook is = nothing to save
            row = {"key": key, "company": j.get("company"), "title": j.get("title"), "location": j.get("location"),
                   "loc_tier": j.get("loc_tier"), "years": j.get("years_req"), "fit": j.get("fit_score"),
                   "link": j.get("link"), "posted": j.get("posted")}
            p["decisions"].append({"key": key, "action": action, "reason": "", "id": jid,
                                   "row": {k: _plain(v) for k, v in row.items()}})
            log_decision(action, "My list", row)
        save_pending(p)
    return status()


def apply_list_changes(tr, decisions: list) -> int:
    by = {str(j.get("id")): j for j in tr.jobs}
    n = 0
    for d in decisions:
        if str(d.get("key", "")).startswith("job:") and str(d.get("id")) in by:
            change_job(by[str(d["id"])], d["action"])
            n += 1
    return n


# ------------------------------------------------------------------ decisions
def decide(body: dict) -> dict:
    keys = body.get("keys") or []
    add = set(body.get("add") or keys)
    action, reason = body.get("action"), str(body.get("reason") or "")
    star = bool(body.get("star"))
    _, _, rows = view()
    by = {r.get("key"): r for r in rows}
    with LOCK:
        p = load_pending()
        for k in keys:
            r = dict(by.get(k) or {"key": k})
            if action == "later":
                LATER.add(k)
                log_decision("Later", reason, r)
                continue
            if action == "add":
                a, why = ("Add", reason) if k in add else ("Skip", "same job, other location")
            elif action == "skip":
                a, why = "Skip", reason
            elif action == "interesting":
                a, why = "Interesting", reason
            elif action == "restore":
                a, why = "Restore", reason
                if r.get("company") is None:
                    for d in reversed(read_decisions()):
                        if d["Key"] == k and d.get("Row"):
                            r = json.loads(d["Row"])
                            break
            else:
                continue
            LATER.discard(k)
            log_decision(a, why, r)
            p["decisions"] = [d for d in p["decisions"] if d["key"] != k]
            p["decisions"].append({"key": k, "action": a, "reason": why, "star": star and a == "Add",
                                   "row": {kk: _plain(v) for kk, v in r.items()}})
        save_pending(p)
    return status()


def save_settings(body: dict) -> dict:
    with LOCK:
        p = load_pending()
        for k in SETTING_KEYS:
            if k in body:
                p["settings"][k] = body[k]
        save_pending(p)
    return status()


def apply_now() -> dict:
    """Write the queued decisions and setting changes into the workbook (and add the jobs marked Add)."""
    with LOCK:
        p = load_pending()
        if not p["decisions"] and not p["settings"]:
            return {**status(), "message": ""}
        if excel_open():
            return {**status(), "message": "The tracker is open in Excel. Save and close it there (Cmd+S, Cmd+W), "
                                           "then press Save to workbook."}
        if scan_running():
            return {**status(), "message": "A job scan is running and would overwrite this. Your decisions are kept: "
                                           "press Save to workbook when it's done (you'll get a notification)."}
        import watcher
        buf = io.StringIO()
        def no_questions(*a, **k):
            raise EOFError  # nobody is at the Terminal to answer
        builtins.input = no_questions
        added = starred = listed = 0
        try:
            with redirect_stdout(buf):
                tr = common.Tracker()
                tr.ensure_settings_rows()
                if p["settings"]:
                    for row in tr.wb["Settings"].iter_rows(min_row=1, max_col=2):
                        for k, label in SETTING_KEYS.items():
                            if row[0].value == label and k in p["settings"]:
                                row[1].value = p["settings"][k]
                    tr.s = common.read_settings(tr.wb)
                    if hasattr(tr, "_apply"):
                        del tr._apply
                rows = sheets.read_new_matches(tr.wb)
                by = {r.get("key"): r for r in rows}
                for d in p["decisions"]:
                    r = by.get(d["key"])
                    if d["action"] == "Restore":
                        if r is None:
                            r = {k: v for k, v in d["row"].items() if k in sheets.NM_KEYS}
                            for k in ("found", "posted"):
                                if r.get(k):
                                    try:
                                        r[k] = dt.datetime.fromisoformat(str(r[k])[:10])
                                    except ValueError:
                                        r[k] = None
                            rows.append(r)
                            by[d["key"]] = r
                        r["action"] = None
                        r["found"] = dt.datetime.combine(dt.date.today(), dt.time())  # a fresh clock for clearing
                    elif r is not None:
                        r["action"] = "Add" if d["action"] == "Add" else "Dismiss"
                watcher.fill_columns(tr, rows)
                rows.sort(key=watcher.nm_order)
                sheets.write_new_matches(tr.wb, rows, n_new=0)
                restored = {str(d["row"].get("link") or "") for d in p["decisions"] if d["action"] == "Restore"}
                sheets.remove_interesting(tr.wb, restored - {""})
                keep = [interesting_item(d, by.get(d["key"])) for d in p["decisions"] if d["action"] == "Interesting"]
                if keep:
                    sheets.add_interesting(tr.wb, keep)
                if any(d["action"] == "Add" for d in p["decisions"]):
                    added = watcher.add_marked(tr)
                listed = apply_list_changes(tr, p["decisions"])
                for d in p["decisions"]:  # Top pick: star the job now that it's on My list
                    if d["action"] == "Add" and d.get("star"):
                        link = str((by.get(d["key"]) or d["row"]).get("link") or "")
                        j = tr.find_by_link(link) if link else None
                        if j is not None:
                            common.set_star(j)
                            starred += 1
                tr.save()
            save_pending({"decisions": [], "settings": {}})
            _VIEW["mtime"] = None
            out = buf.getvalue()
            unread = len(re.findall(r"couldn't read", out))
            msg = "Saved to the workbook." + (f" Added {added} job(s) to My list." if added else "")
            if starred:
                msg += f" {starred} top pick(s) at the top of My list."
            if listed:
                msg += f" {listed} change(s) on My list saved."
            if keep:
                msg += f" {len(keep)} job(s) put on the Interesting tab."
            if unread:
                msg += f" {unread} posting(s) couldn't be read (left marked Add on New Matches; probably taken down)."
            return {**status(), "message": msg, "log": out[-3000:]}
        except Exception as e:
            return {**status(), "message": f"Couldn't save ({type(e).__name__}: {e}). Your decisions are kept; "
                                           f"try Save again.", "log": buf.getvalue()[-3000:]}


class _NoAI:  # adding from the board never waits on an AI
    enabled, reason, model = False, "not used here", ""

    def __getattr__(self, name):
        return lambda *a, **k: None


def scan_running() -> bool:
    """A Check Jobs / auto scan has the tracker open and will save over anything written now."""
    import os
    try:
        os.kill(int((APP / "auto_scan.lock").read_text().strip()), 0)
        return True
    except (OSError, ValueError):
        return False


def add_job_now(body: dict) -> dict:
    """The board's "+ Add a job" box: a job the scans didn't find (LinkedIn, Handshake, a friend's link...). Reads the
    link, or the posting text pasted in the box for sites that need you signed in. Top pick = star it."""
    url = str(body.get("url") or "").strip()
    text = str(body.get("text") or "").strip()
    star = bool(body.get("star"))
    hint = {k: str(body.get(k) or "").strip() or None for k in ("company", "title")}
    if not re.match(r"https?://\S+$", url):
        return {"ok": False, "message": "Paste the job's link (it starts with https://)."}
    if text and len(text) < 200:
        return {"ok": False, "message": "The pasted posting looks too short. On the posting page press Cmd+A, "
                                        "Cmd+C, then paste it all here (menus and all are fine)."}
    with LOCK:
        if excel_open():
            return {"ok": False, "message": "The tracker is open in Excel. Save and close it there (Cmd+S, Cmd+W), "
                                            "then press Add again."}
        if scan_running():
            return {"ok": False, "message": "A job scan is running and would overwrite this. Try again when it's "
                                            "done (you'll get a notification)."}
        import add_job
        buf = io.StringIO()

        def no_questions(*a, **k):
            raise EOFError
        builtins.input = no_questions
        try:
            with redirect_stdout(buf):
                tr = common.Tracker()
                d = add_job.extract_from_text(text, url, None) if text else None
                if d is not None and len(d.get("description") or "") < 200:
                    d = None
                if d is not None and not d.get("title") and not hint["title"]:
                    return {"ok": False, "need": "title", "message": "Couldn't tell the job title from the pasted "
                                                                     "text. Type it in the Job title box and press Add."}
                if d is not None and not hint["company"] and re.sub(r"[^a-z]", "", str(d.get("company") or "").lower()) \
                        in ("", "linkedin", "handshake", "joinhandshake", "indeed", "glassdoor", "ziprecruiter"):
                    return {"ok": False, "need": "company", "message": "Couldn't tell the company from the pasted "
                                                                       "text. Type it in the Company box and press Add."}
                h = {k: v for k, v in hint.items() if v} or None
                res = add_job.add_one(tr, _NoAI(), url, hint=h, quick=True, posting=d, star=star)
                if res == "unread":
                    return {"ok": False, "need": "text", "message": "Couldn't read that page (LinkedIn, Handshake "
                            "and some others need you signed in). Open the posting, press Cmd+A then Cmd+C, paste "
                            "it in the Posting text box and press Add again."}
                j = tr.find_by_link(url)
                if j is None and res == "exists":
                    j = tr.find_duplicate({"link": url, "title": (d or {}).get("title") or hint["title"],
                                           "company": (d or {}).get("company") or hint["company"],
                                           "description": (d or {}).get("description")})
                    if j is not None and star:
                        common.set_star(j)
                if res == "added" and j is not None and (hint["title"] or hint["company"]):
                    import scoring  # what you typed wins over what was read from the page
                    if hint["title"] and hint["title"] != j.get("title"):
                        j["title"], j["track"], j["role_type"] = hint["title"], None, None
                        j["fit_score"], j["fit_notes"] = scoring.fit(j, tr.s, None)
                    if hint["company"]:
                        j["company"], j["co_priority"] = hint["company"], None
                tr.save()
        except Exception as e:
            return {"ok": False, "message": f"Couldn't add it ({type(e).__name__}: {e}).", "log": buf.getvalue()[-2000:]}
        what = f"#{j['id']} {j.get('title') or '(no title)'} @ {j.get('company') or '?'}" if j else "the job"
        st = " Top pick: it's at the top of My list." if j and common.is_starred(j) else ""
        if res == "exists":
            where = "on My list" if j is None or common.tab_for(j) == "To Apply" else \
                f"in your tracker ({'Applied' if common.tab_for(j) == 'Applied' else 'closed: ' + str(j.get('status'))})"
            return {"ok": True, "message": f"Already {where}: {what}.{st}"}
        return {"ok": True, "message": f"Added {what} to My list.{st} Check the company and title there if the page "
                                       f"was unusual."}


def _safe(s: str, n=60) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", str(s or "")).strip("-")[:n] or "job"


def interesting_item(d: dict, live: dict | None) -> dict:
    """A row for the Interesting tab, with the posting's full text saved to app/saved_postings (postings get taken
    down; the text stays)."""
    r = dict(d.get("row") or {})
    if live:
        r.update({k: v for k, v in live.items() if v not in (None, "")})
    r["why"] = d.get("reason") or ""
    desc = (_cache().get(r.get("link")) or {}).get("t") if r.get("link") else None
    if desc:
        SAVED.mkdir(exist_ok=True)
        f = SAVED / f"{dt.date.today().isoformat()}_{_safe(r.get('company'), 30)}_{_safe(r.get('title'))}.txt"
        head = [f"{r.get('company')} - {r.get('title')}", f"Location: {r.get('location') or ''}",
                f"Link: {r.get('link') or ''}", f"Saved: {dt.date.today().isoformat()}"
                + (f" (why: {r['why']})" if r["why"] else ""), "", ""]
        try:
            f.write_text("\n".join(head) + desc, encoding="utf-8")
            r["file"] = f"app/saved_postings/{f.name}"
        except OSError:
            pass
    return r


RESUMES_URL = "http://127.0.0.1:8790/"
RESUMES_CMD = common.ROOT.parent / "Resume Builder" / "Resume Builder.command"
RESUMES_LINK = ('<a class="ext" id="resumes" href="http://127.0.0.1:8790/" target="_blank" rel="noopener" '
                'title="Open the Resume Builder (started for you if it isn\'t running)">Resume Builder ↗</a>')
_resumes_started = [0.0]


def _port_open(port: int) -> bool:
    import socket
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def open_resumes() -> dict:
    """The Resume Builder link: open the Resume Builder's page if it's running; otherwise start it, the same as
    double-clicking Resume Builder.command (it opens its own tab when it's ready)."""
    if _port_open(8790):
        return {"state": "running", "url": RESUMES_URL}
    if not RESUMES_CMD.exists():
        return {"state": "missing", "message": f"Couldn't find Resume Builder.command in {RESUMES_CMD.parent}. "
                                                "Start the Resume Builder from its own folder."}
    if time.time() - _resumes_started[0] > 30:  # a second click while it's starting doesn't start a second copy
        import subprocess
        try:
            subprocess.Popen(["open", str(RESUMES_CMD)])
        except OSError as e:
            return {"state": "missing", "message": f"Couldn't start the Resume Builder ({e}). Double-click "
                                                    "Resume Builder.command in the Resume Builder folder."}
        _resumes_started[0] = time.time()
    return {"state": "starting", "message": "Starting the Resume Builder... its page opens in its own tab in a few seconds."}


def scans_info() -> dict:
    """For the Settings tab and the long-break note: the automatic scan, Catch up, and the last scan."""
    import auto_scan
    import watcher
    s, _, _ = view()
    st = auto_scan.load()
    running = scan_running()
    cu = st.get("catchup") or {}
    if cu.get("state") in ("starting", "running") and not running:
        started = cu.get("started") or ""
        try:  # a catch-up that never got going (or a crashed one) shouldn't show as running forever
            stale = (dt.datetime.now() - dt.datetime.fromisoformat(started)).total_seconds() > 120
        except ValueError:
            stale = True
        if stale:
            cu = {**cu, "state": "error", "message": cu.get("message") or "it didn't start (see app/debug/auto_scan.log)"}
    active = [w for w in _VIEW["wl"] if watcher.is_active(w)]
    checked = [d for d in (common.to_date(w.get("checked")) for w in active) if isinstance(d, dt.date)]
    last = max(checked) if checked else None
    ws = watcher.load_state()
    avail = auto_scan.schedule_available()
    return {"auto": {"available": avail, "on": auto_scan.schedule_state() if avail else False,
                     "last_done": st.get("last_done"), "last_found": st.get("last_found")},
            "running": running, "catchup": cu, "progress": auto_scan.catchup_progress() if cu.get("state") == "running" else {},
            "first_days": watcher.first_days(s), "cap": int(common.num(s.get("watch_days"), 14)),
            "companies": sorted((w.get("company") or "") for w in active if w.get("company")),
            "last_scan": last.isoformat() if last else None,
            "days_since": (dt.date.today() - last).days if last else None, "gap": ws.get("gap")}


def status() -> dict:
    p = load_pending()
    return {"pending": len(p["decisions"]) + (1 if p["settings"] else 0), "excel": excel_open(),
            "adds": sum(1 for d in p["decisions"] if d["action"] == "Add")}


# ------------------------------------------------------------------ web
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body, ctype="application/json", code=200):
        data = body.encode() if isinstance(body, str) else json.dumps(body, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path == "/":
                page = PAGE_HTML if RESUMES_CMD.parent.exists() else PAGE_HTML.replace(RESUMES_LINK, "")
                return self._send(page, "text/html")
            if u.path == "/api/list":
                f = {k: set(x for x in q[k].split(",") if x) for k in LIST_FACETS if q.get(k)}
                f["q"] = q.get("q", "")
                jobs, counts, totals, rules = list_jobs(q.get("which", "todo"), f, q.get("sort", "fit"))
                show_all = q.get("all") == "1"
                page = max(0, int(q.get("page", 0)))
                part = jobs if show_all else jobs[page * PAGE:(page + 1) * PAGE]
                import linkcheck
                st = linkcheck.load_state()
                return self._send({**status(), "total": len(jobs), "page": page, "counts": counts, "totals": totals,
                                   "jobs": [job_json(j, rules, st, not show_all) for j in part]})
            if u.path == "/api/posting":
                return self._send({"text": posting_text(q.get("id"))})
            if u.path == "/api/cards":
                f = {k: set(x for x in q[k].split(",") if x) for k in FACETS if q.get(k)}
                f["q"] = q.get("q", "")
                s, all_cards, counts = cards(q.get("show", "review"), f, q.get("sort", "new"))
                # start = the first card to show. Next 5 starts after the cards still on screen (decided cards
                # leave the list, so a fixed page number would jump past the ones that moved up). Past the end
                # (the last cards were just decided) it goes back to the top: the jobs passed over with Next.
                start = max(0, int(q.get("start") or int(q.get("page") or 0) * PAGE))
                wrapped = 0 < len(all_cards) <= start
                if start >= len(all_cards):
                    start = 0
                part = all_cards[start:start + PAGE]
                latest = max((d for g in all_cards for d in (_found(r) for r in g) if d), default=None)
                far, rest = clear_days(s)
                return self._send({**status(), "total": len(all_cards), "start": start, "wrapped": wrapped,
                                   "counts": counts, "clears": recent_clears(), "clear_far": far, "clear_days": rest,
                                   "latest": latest.isoformat() if latest else None,
                                   "cards": [card_json(g, s) for g in part]})
            if u.path == "/api/settings":
                s, _, _ = view()
                reasons = [x.strip() for x in str(s.get("review_skip_reasons") or "").split(",") if x.strip()][:9]
                ints = [x.strip() for x in str(s.get("review_interest_reasons") or "").split(",") if x.strip()][:9]
                return self._send({k: s.get(k) for k in SETTING_KEYS} | {"reasons": reasons, "ints": ints})
            if u.path == "/api/scans":
                return self._send(scans_info())
            if u.path == "/api/status":
                return self._send(status())
        except Exception as e:
            return self._send({"error": f"{type(e).__name__}: {e}"}, code=500)
        self._send({"error": "not found"}, code=404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
            if self.path == "/api/decide":
                return self._send(decide(body))
            if self.path == "/api/settings":
                return self._send(save_settings(body))
            if self.path == "/api/apply":
                return self._send(apply_now())
            if self.path == "/api/list-act":
                return self._send(list_act(body))
            if self.path == "/api/add-job":
                return self._send(add_job_now(body))
            if self.path == "/api/catchup":
                import auto_scan
                import watcher
                s, _, _ = view()
                ok, text = auto_scan.start_catchup(watcher.first_days(s), str(body.get("company") or ""))
                return self._send({"ok": ok, "message": text, **scans_info()})
            if self.path == "/api/autoscan":
                import auto_scan
                ok, text = auto_scan.schedule_on() if body.get("on") else auto_scan.schedule_off()
                return self._send({"ok": ok, "message": text, **scans_info()})
            if self.path == "/api/open-resumes":
                return self._send(open_resumes())
            if self.path == "/api/quit":
                res = apply_now()
                self._send(res)
                if not load_pending()["decisions"]:
                    threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
        except Exception as e:
            return self._send({"error": f"{type(e).__name__}: {e}"}, code=500)
        self._send({"error": "not found"}, code=404)


PAGE_HTML = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>My Job Board</title>
<style>
:root{--bg:#f6f7f9;--card:#fff;--fg:#1f2328;--mut:#5b6472;--line:#dfe3e8;--acc:#0b63ce;--ok:#1a7f37;--no:#b42318;--warn:#b54708;--warnbg:#fff4e5;--chip:#eef1f5}
@media (prefers-color-scheme:dark){:root{--bg:#0f1115;--card:#171a20;--fg:#e6e9ee;--mut:#9aa3af;--line:#2a2f38;--acc:#4c9aff;--ok:#3fb950;--no:#f85149;--warn:#f0a35e;--warnbg:#2b2113;--chip:#232833}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
header button.lnk{background:none;border:0;padding:0;font:inherit;font-size:14px;color:var(--acc);cursor:pointer;white-space:nowrap}header button.lnk:hover{text-decoration:underline}
header a.ext{font-size:14px;color:var(--acc);text-decoration:none;white-space:nowrap}header a.ext:hover{text-decoration:underline}
header{position:sticky;top:0;z-index:5;background:var(--card);border-bottom:1px solid var(--line);padding:10px 20px;display:flex;gap:12px;align-items:center;flex-wrap:wrap}
h1{font-size:17px;margin:0 8px 0 0}.tabs button{border:0;background:none;color:var(--mut);font:inherit;padding:6px 8px;border-radius:6px;cursor:pointer}
.tabs button.on{background:var(--chip);color:var(--fg);font-weight:600}.sp{flex:1}
.pend{font-size:13px;color:var(--mut)}.pend b{color:var(--fg)}button.act{border:1px solid var(--line);background:var(--card);color:var(--fg);border-radius:6px;padding:5px 10px;font:inherit;font-size:14px;cursor:pointer}
button.act:hover{border-color:var(--acc)}main{max-width:980px;margin:0 auto;padding:16px 20px 80px}
.msg{margin:0 0 12px;padding:10px 14px;border-radius:8px;background:var(--chip);font-size:14px;display:none}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:0 0 14px;outline:none}
.card.focus{border-color:var(--acc);box-shadow:0 0 0 2px color-mix(in srgb,var(--acc) 25%,transparent)}
.card.done{opacity:.45}.top{display:flex;gap:10px;align-items:baseline;flex-wrap:wrap}.co{font-weight:600}.ti{font-size:16px;font-weight:600}
.g{font-size:12px;padding:1px 8px;border-radius:999px;background:var(--chip);color:var(--mut)}.g.Referral{background:#e7f6ec;color:#1a7f37}.g.Top{background:#e8f0fe;color:#0b57d0}
@media (prefers-color-scheme:dark){.g.Referral{background:#16341f;color:#56d364}.g.Top{background:#14243f;color:#79b0ff}}
.facts{display:flex;gap:14px;flex-wrap:wrap;color:var(--mut);font-size:13.5px;margin:6px 0}.facts b{color:var(--fg);font-weight:600}
.watch{display:flex;gap:6px;flex-wrap:wrap;margin:6px 0}.w{font-size:12px;background:var(--warnbg);color:var(--warn);border-radius:999px;padding:1px 9px;font-weight:600}
.w.f{background:var(--chip);color:var(--fg);border:1px solid var(--line)}.locs{margin:6px 0;font-size:14px}.locs label{display:block;padding:2px 0}.req,.notes{font-size:13.5px;color:var(--mut);margin:4px 0}
.grey{font-size:13px;color:var(--no)}details{margin:8px 0 2px}summary{cursor:pointer;color:var(--acc);font-size:14px}
.desc{white-space:pre-wrap;font-size:14px;max-height:420px;overflow:auto;border-top:1px solid var(--line);margin-top:6px;padding-top:8px}
.desc mark{background:var(--warnbg);color:var(--warn);font-weight:600}
.btns{display:flex;gap:8px;margin-top:10px;align-items:center;flex-wrap:wrap}.btns button{font:inherit;border-radius:7px;padding:6px 14px;cursor:pointer;border:1px solid var(--line);background:var(--card);color:var(--fg)}
.btns .add{border-color:var(--ok);color:var(--ok)}.btns .skip{border-color:var(--no);color:var(--no)}.btns kbd{font-size:11px;color:var(--mut);margin-left:4px}
.reasons{display:none;gap:6px;flex-wrap:wrap}.reasons button{font-size:13px;padding:3px 10px}.reasons.on{display:flex}
.nav{display:flex;gap:10px;align-items:center;justify-content:center;margin:18px 0;color:var(--mut)}
.help{font-size:12.5px;color:var(--mut);text-align:center}.set label{display:block;font-weight:600;margin:14px 0 4px}.set textarea,.set input{width:100%;font:inherit;padding:8px;border:1px solid var(--line);border-radius:7px;background:var(--card);color:var(--fg)}
.set .hint{font-size:13px;color:var(--mut)}a{color:var(--acc)}
#cover{position:fixed;inset:0;background:color-mix(in srgb,var(--bg) 80%,transparent);display:none;align-items:center;justify-content:center;z-index:20;text-align:center}#cover.on{display:flex}#cover div{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:22px 28px;max-width:460px}
#fbox,#sbox{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:8px 14px;margin:0 0 14px}#fbox summary{color:var(--fg);font-size:14px}#fbox summary span{color:var(--mut);font-weight:400}
.frow{display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin:7px 0}.frow b{font-size:12.5px;color:var(--mut);width:70px;font-weight:600}
.fc{font:inherit;font-size:13px;border:1px solid var(--line);background:var(--card);color:var(--fg);border-radius:999px;padding:2px 10px;cursor:pointer}.fc span{color:var(--mut);font-size:12px;margin-left:3px}
.fc.on{background:var(--acc);border-color:var(--acc);color:#fff}.fc.on span{color:#e8f0fe}.fc.zero{opacity:.45}
#fq,#sq{font:inherit;font-size:13px;padding:3px 9px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg);width:220px}#sq{width:260px}
.nudge{margin:0 0 12px;padding:10px 14px;border-radius:8px;background:var(--warnbg);color:var(--warn);font-size:14px}.nudge button{margin-left:8px}
.g.new{background:#e5f4e4;color:#1e7b34;font-weight:600}
.btns .int{border-color:#7a5af8;color:#7a5af8}.btns .star{border-color:#b7791f;color:#b7791f}.btns .star.on{background:#fdf3d8}
.g.tp{background:#fdf3d8;color:#8a5a00;font-weight:600}.g.rb{background:#e7f1fb;color:#1d4f86}.g.lcbad{background:var(--warnbg);color:var(--warn)}.ti a{color:inherit;text-decoration:none}.ti a:hover{text-decoration:underline}
#lbox{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:8px 14px;margin:0 0 14px}#lbox .gap{width:18px}#lq{font:inherit;font-size:13px;padding:3px 9px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg);width:240px}
.ltab{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:10px;font-size:14px}.ltab th{text-align:left;font-size:12.5px;color:var(--mut);font-weight:600;padding:8px 8px;border-bottom:1px solid var(--line)}
.ltab td{padding:7px 8px;border-bottom:1px solid var(--line);vertical-align:top}.ltab tr:last-child td{border-bottom:0}.ltab .sub{font-size:12.5px;color:var(--mut)}.ltab a{color:var(--fg)}
.ltab td:nth-child(6){white-space:nowrap}.ltab td.rb{white-space:nowrap;text-align:right}.ltab td.rb button{font:inherit;font-size:12.5px;border:1px solid var(--line);background:var(--card);color:var(--fg);border-radius:6px;padding:2px 8px;cursor:pointer;margin-left:4px}
.ltab td.rb .reasons{display:none}.ltab td.rb .reasons.on{display:inline}.tpb{border:0;background:none;font-size:18px;line-height:1;cursor:pointer;color:var(--mut);padding:0}.tpb.on{color:#d69e2e}
#msg button{margin-left:8px}#msg textarea{margin-top:8px;font:inherit;font-size:13px}
.addbox label{display:block;font-weight:600;margin:10px 0 4px;font-size:14px}.addbox label span,.addbox .hint{font-weight:400;color:var(--mut);font-size:13px}
.addbox input[type=text],.addbox textarea{width:100%;font:inherit;font-size:14px;padding:7px 9px;border:1px solid var(--line);border-radius:7px;background:var(--card);color:var(--fg)}
.addbox .two{display:flex;gap:12px}.addbox .two>div{flex:1}.addbox label.chk{font-weight:400}#a_msg{font-size:14px;color:var(--mut)}#a_msg.bad{color:var(--no)}#a_msg.good{color:var(--ok)}
.reasons input{font:inherit;font-size:13px;padding:3px 8px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg);display:none}.reasons.other input{display:inline-block}
</style></head><body>
<header><h1>My Job Board</h1>
<div class="tabs"><button data-t="review" class="on">New matches</button><button data-t="list">My list</button><button data-t="interesting">Interesting</button><button data-t="skipped">Skipped</button><button data-t="greyed">Filtered out</button><button data-t="settings">Settings</button></div>
<div class="sp"></div><button class="lnk" id="addjob" title="Add a job from LinkedIn, Handshake or any link to My list">+ Add a job</button><a class="ext" id="resumes" href="http://127.0.0.1:8790/" target="_blank" rel="noopener" title="Open the Resume Builder (started for you if it isn't running)">Resume Builder ↗</a><span class="pend" id="pend"></span><button class="act" id="save">Save to workbook</button><button class="act" id="quit">Done: save and close</button></header>
<div id="cover"><div><b id="covt">Saving to the workbook...</b><p id="covp"></p></div></div>
<main><div class="card addbox" id="addbox" hidden><b>Add a job from LinkedIn, Handshake or any link</b>
<label>Link</label><input type="text" id="a_url" placeholder="https://...">
<label>Posting text <span>only if the page needs you signed in (LinkedIn, Handshake): open the posting, press Cmd+A then Cmd+C, and paste it here</span></label><textarea id="a_text" rows="4"></textarea>
<div class="two"><div><label>Job title <span>(optional; fills in or corrects what's read)</span></label><input type="text" id="a_title"></div><div><label>Company <span>(optional)</span></label><input type="text" id="a_co"></div></div>
<label class="chk"><input type="checkbox" id="a_star"> &#9733; Top pick: put it at the top of My list</label>
<div class="btns"><button class="add" id="a_go">Add</button><button id="a_close">Close</button><span id="a_msg"></span></div></div>
<div class="msg" id="msg"></div><div id="filters"></div><div id="nudge"></div><div id="list"></div><div class="nav" id="nav"></div>
<p class="help" id="help">Keys: <b>O</b> open the posting · <b>A</b> add · <b>T</b> top pick (add it to the top of My list) · <b>S</b> skip (then a number for the reason, <b>O</b> to type your own, Enter for none) · <b>I</b> interesting, for a side project (reasons the same way) · <b>L</b> later · <b>J/K</b> next/previous job · <b>E</b> description · <b>N/P</b> next/previous 5 · <b>F</b> show/hide the view options<br>Your decisions are recorded as you go and written to the workbook when you press <b>Save</b> or <b>Done</b> (or close the Terminal window).</p></main>
<script>
let tab="review",page=0,start=0,data=null,focus=0,reasons=[],ints=[];
const $=s=>document.querySelector(s),esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const store={get(k,d){try{const v=localStorage.getItem(k);return v?JSON.parse(v):d}catch(e){return d}},set(k,v){try{localStorage.setItem(k,JSON.stringify(v))}catch(e){}}};
let fmore=store.get("jt_fmore",false);const T12=["1","2","u"],t12=()=>JSON.stringify([...(filt.tier||[])].sort())===JSON.stringify(T12);
let swhy="",sq="";  // Skipped tab: who skipped (""=all, "me", "cleared") and its search
let filt={},sort="new",fopen=store.get("jt_fopen",true),fq="";  // the board opens on everything, newest first
const TRACK=["Track",["eng","adj"],{eng:"Engineering",adj:"Other engineering / adjacent"}];
const FL={tier:["Tier",["1","2","u","3","4"],{u:"? (unclear)"}],yrs:["Years",["0-2","3+","none"],{none:"not stated"}],age:["Posted",["7","14","old","none"],{"7":"this week","14":"last 2 weeks",old:"older",none:"no date"}],role:["Role",null,{}],track:TRACK,
found:["Found",["latest","7","old","none"],{latest:"latest scan",7:"this week",old:"older",none:"no date"}],prio:["Priority",null,{"-":"not on Watchlist"}],grp:["Group",["Referral","Top","Other"],{}],pay:["Pay",["listed","none"],{none:"not listed"}]};
const FMORE=["found","prio","grp","pay"];  // under More filters
const ORDERS=[["new","Newest found"],["mine","My order"],["years","Fewest years"]];
const filtered=()=>tab==="review"||tab==="greyed";
async function api(p,b){const r=await fetch(p,b?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b)}:{});return r.json()}
function msg(t){const m=$("#msg");m.textContent=t||"";m.style.display=t?"block":"none"}
function pend(st){$("#pend").title=st.pending?"Recorded here; written to the workbook when you press Save or Done":"";$("#pend").innerHTML=st.pending?`<b>${st.pending}</b> unsaved`+(st.excel?" · close the tracker in Excel before saving":""):(st.excel?"Tracker is open in Excel":"Everything is saved");$("#save").disabled=!st.pending}
function cover(on,t,p){$("#cover").classList.toggle("on",on);if(t)$("#covt").textContent=t;$("#covp").textContent=p||""}
async function save(quit){const st=await api("/api/status");if(st.excel){msg("The tracker is open in Excel. Save and close it there (Cmd+S, Cmd+W), then press Save again.");return false}
cover(true,quit?"Saving and closing...":"Saving to the workbook...",st.adds?`Adding ${st.adds} job(s) to My list: about ${Math.max(5,st.adds*6)} seconds.`:"A few seconds.");
const r=await api(quit?"/api/quit":"/api/apply",{});cover(false);if(quit&&!r.pending){document.body.innerHTML=`<main><h2>Saved. You can close this tab.</h2><p>${esc(r.message||"")}</p></main>`;return true}msg(r.message);return true}
function mark(text,words){let t=esc(text);for(const w of words){const re=new RegExp("(?<![\\w])("+w.replace(/[.*+?^${}()|[\]\\]/g,"\\$&")+")(?![\\w])","gi");t=t.replace(re,"<mark>$1</mark>")}return t}
function query(){let q=`show=${tab}&start=${start}&sort=${sort}`;if(filtered()){for(const k in FL)if(filt[k]&&filt[k].length)q+=`&${k}=${encodeURIComponent(filt[k].join(","))}`;if(fq)q+=`&q=${encodeURIComponent(fq)}`}else if(tab==="skipped"){if(swhy)q+=`&why=${swhy}`;if(sq)q+=`&q=${encodeURIComponent(sq)}`}return q}
let seq=0;  // only the newest request's answer is shown (typing fast sends several)
function keepInput(sel,fn){const o=$(sel),live=o&&document.activeElement===o?{v:o.value,s:o.selectionStart,e:o.selectionEnd}:null;fn();const n=$(sel);if(n&&live){n.value=live.v;n.focus();n.setSelectionRange(live.s,live.e)}}
async function load(){msg("");setHelp();if(tab==="list")return loadList();if(tab==="settings"){$("#filters").innerHTML="";$("#nudge").innerHTML="";return settings()}const my=++seq;const d=await api(`/api/cards?${query()}`);if(my!==seq)return;data=d;if(data.error){msg(data.error);return}start=data.start??0;pend(data);keepInput(tab==="skipped"?"#sq":"#fq",renderFilters);render();if(tab==="review"){clearNote();breakNote()}
if(data.wrapped)msg("That was the end of the list. Back to the top: these are the jobs you passed with Next.")}
function skipBar(){const c=(data.counts||{}).why||{},all=(c.me||0)+(c.cleared||0);$("#nudge").innerHTML="";
$("#filters").innerHTML=`<div id="sbox"><div class="frow"><b>Show</b>${[["","All",all],["me","Skipped by me",c.me||0],["cleared","Cleared (no decision)",c.cleared||0]].map(([v,l,n])=>`<button class="fc${swhy===v?" on":""}" data-why="${v}">${l}<span>(${n})</span></button>`).join("")}</div><div class="frow"><b>Search</b><input id="sq" placeholder="company, title, place or reason" value="${esc(sq)}"></div></div>`;
$("#filters").querySelectorAll("[data-why]").forEach(b=>b.onclick=()=>{swhy=b.dataset.why;refilter()});
let t;$("#sq").oninput=()=>{clearTimeout(t);t=setTimeout(()=>{sq=$("#sq").value.trim();refilter()},350)}}
function clearNote(){const seen=store.get("jt_clear_seen","");const c=(data.clears||[]).filter(x=>x.stamp>seen);const n=c.reduce((a,x)=>a+x.n,0);if(!n)return;const last=c[c.length-1].stamp;
$("#nudge").insertAdjacentHTML("afterbegin",`<div class="nudge" id="cnote">${n} job${n>1?"s":""} you hadn't decided on moved to Skipped (${data.clear_far&&data.clear_days?`no decision: Tier 4 after ${data.clear_far} days, the rest after ${data.clear_days}`:"no decision in time"}). Bring back puts one back.<button class="act" id="cseen">See them</button><button class="act" id="cok">OK</button></div>`);
$("#cseen").onclick=()=>{store.set("jt_clear_seen",last);swhy="cleared";sq="";document.querySelector('.tabs button[data-t="skipped"]').click()};
$("#cok").onclick=()=>{store.set("jt_clear_seen",last);$("#cnote").remove()}}
function label(k,v){const m=FL[k][2];return m[v]??(k==="prio"?"P"+v:v)}
function summary(){const on=[sort==="new"?"newest found first":sort==="years"?"fewest years first":"my order"].concat(Object.keys(FL).filter(k=>filt[k]&&filt[k].length).map(k=>FL[k][0]+" "+filt[k].map(v=>label(k,v)).join(", ")));if(fq)on.push(`"${fq}"`);return on.join(" · ")+(on.length===1?" · everything":"")}
function renderFilters(){const F=$("#filters");if(tab==="skipped")return skipBar();if(!filtered()){F.innerHTML="";$("#nudge").innerHTML="";return}const c=data.counts||{};
const row=k=>{let vals=FL[k][1];const have=c[k]||{};if(!vals){vals=Object.keys(have).sort((a,b)=>k==="prio"?(a==="-")-(b==="-")||a-b:(have[b]-have[a]));}
const sel=filt[k]||[];vals=vals.filter(v=>have[v]||sel.includes(v));if(!vals.length)return"";
return `<div class="frow"><b>${FL[k][0]}</b>${vals.map(v=>`<button class="fc${sel.includes(v)?" on":""}${have[v]?"":" zero"}" data-f="${k}" data-v="${esc(v)}">${esc(label(k,v))}<span>(${have[v]||0})</span></button>`).join("")}</div>`};
const main=Object.keys(FL).filter(k=>!FMORE.includes(k)).map(row).join(""),more=FMORE.map(row).join(""),nmore=FMORE.filter(k=>filt[k]&&filt[k].length).length,any=Object.keys(filt).some(k=>filt[k]&&filt[k].length)||fq;
F.innerHTML=`<details id="fbox" ${fopen?"open":""}><summary>View <span>· ${esc(summary())}</span></summary><div class="frow"><b>Order</b>${ORDERS.map(([k,l])=>`<button class="fc${sort===k?" on":""}" data-s="${k}">${l}</button>`).join("")}<button class="fc${t12()?" on":""}" id="ft12" title="Only Tier 1, 2 and unclear places (tap again for all tiers)">Tier 1-2</button><button class="act" id="fclear" ${any?"":"disabled"} title="Show everything again (keeps the order)">Clear filters</button></div>${main}${more?`<details id="fmore" ${fmore||nmore?"open":""}><summary>More filters${nmore?` (${nmore} on)`:""}</summary>${more}</details>`:""}<div class="frow"><b>Search</b><input id="fq" placeholder="company, title or place" value="${esc(fq)}"></div><div class="hint" style="font-size:12.5px;color:var(--mut)">Order changes only the order; your filters stay. Tap a chip to show only those; tap again to undo. No chip picked in a row = all of them. Numbers = jobs you'd see with your other filters.</div></details>`;
$("#fbox").ontoggle=()=>{fopen=$("#fbox").open;store.set("jt_fopen",fopen)};
if($("#fmore"))$("#fmore").ontoggle=()=>{fmore=$("#fmore").open;store.set("jt_fmore",fmore)};
F.querySelectorAll(".fc[data-f]").forEach(b=>b.onclick=()=>{const k=b.dataset.f,v=b.dataset.v;const s=new Set(filt[k]||[]);s.has(v)?s.delete(v):s.add(v);filt[k]=[...s];refilter()});
$("#fclear").onclick=()=>{filt={};fq="";refilter()};$("#ft12").onclick=()=>{if(t12())delete filt.tier;else filt.tier=[...T12];refilter()};
F.querySelectorAll(".fc[data-s]").forEach(b=>b.onclick=()=>{sort=b.dataset.s;refilter()});
let tmr;$("#fq").oninput=e=>{clearTimeout(tmr);tmr=setTimeout(()=>{fq=$("#fq").value.trim();start=0;focus=0;load()},350)};
const N=$("#nudge");N.innerHTML="";if(tab==="review"&&filt.tier&&filt.tier.length&&data.total<=5){const more=Object.entries(c.tier||{}).filter(([v,n])=>n&&!filt.tier.includes(v));
if(more.length){N.innerHTML=`<div class="nudge">${data.total?`Only ${data.total} job(s) left`:"Nothing left"} in Tier ${filt.tier.map(v=>label("tier",v)).join(", ")}. ${more.map(([v,n])=>`Tier ${esc(label("tier",v))} has ${n}`).join(", ")}.<button class="act" id="more">Include them</button></div>`;
$("#more").onclick=()=>{filt.tier=[...new Set([...filt.tier,...more.map(x=>x[0])])];refilter()}}}}
function refilter(){start=0;focus=0;load()}
function cardNext(){const shown=document.querySelectorAll(".card[data-i]").length,gone=document.querySelectorAll(".card[data-i].done").length;start+=shown-gone;focus=0;load()}
function cardPrev(){start=Math.max(0,start-5);focus=0;load()}
function rbox(kind,list){return `<span class="reasons" data-kind="${kind}">${list.map((r,j)=>`<button data-r="${esc(r)}">${j+1} ${esc(r)}</button>`).join("")}<button data-o="1">O other...</button><input placeholder="type a reason, Enter"><button data-r="">no reason</button></span>`}
function render(){const L=$("#list");if(!data.cards.length){L.innerHTML=`<p class="help">${tab==="review"?(data.total===0&&filtered()?"Nothing left to review with these filters. New jobs arrive with the next scan.":"Nothing left to review."):"Nothing here."}</p>`;$("#nav").innerHTML="";return}
L.innerHTML=data.cards.map((c,i)=>{const multi=c.rows.length>1;const locs=c.rows.map((r,j)=>multi?`<label><input type="checkbox" data-k="${esc(r.key)}" ${j===0?"checked":""}> ${esc(r.location)} · Tier ${esc(r.tier??"?")}${r.pay&&r.pay!==c.pay?" · "+esc(r.pay):""} · <a href="${esc(r.link)}" target="_blank">open</a></label>`:`${esc(r.location)} · Tier ${esc(r.tier??"?")} · <a href="${esc(r.link)}" target="_blank">open posting</a>`).join("");
const act=(tab==="skipped"||tab==="interesting")?`<button class="add" data-a="restore">Bring back</button>`:`<button class="add" data-a="add">Add<kbd>A</kbd></button><button class="star" data-a="star" title="Add it as a top pick: it goes to the top of My list">&#9733; Top pick<kbd>T</kbd></button><button class="skip" data-a="skip">Skip<kbd>S</kbd></button><button class="int" data-a="interesting">Interesting<kbd>I</kbd></button><button data-a="later">Later<kbd>L</kbd></button>${rbox("skip",reasons)}${rbox("interesting",ints)}`;
return `<div class="card" tabindex="0" data-i="${i}"><div class="top"><span class="co">${esc(c.company)}</span><span class="g ${esc(c.group)}">${esc(c.group)}</span>${c.role?`<span class="g">${esc(c.role)}</span>`:""}${c.prio?`<span class="g">P${esc(c.prio)}</span>`:""}${c.found&&c.found===data.latest&&tab==="review"?`<span class="g new">New</span>`:""}</div>
<div class="ti">${esc(c.title)}</div><div class="facts"><span>Years <b>${c.years??"not stated"}</b></span><span>Fit <b>${c.fit??"?"}</b>/10</span><span>Pay <b>${esc(c.pay||"not listed")}</b></span><span>Posted <b>${c.posted?esc(c.posted)+" ("+c.ago+"d ago)":"?"}</b></span><span>Found <b>${c.found?esc(c.found):"?"}</b></span>${multi?`<span><b>${c.rows.length}</b> locations</span>`:""}</div>
${c.watch.length||c.flags.length?`<div class="watch">${c.flags.map((w,i)=>`<span class="w f" title="${esc((c.flag_tips||[])[i]||"")}">${esc(w)}</span>`).join("")}${c.watch.map(w=>`<span class="w">${esc(w)}</span>`).join("")}</div>`:""}
<div class="locs">${locs}</div>${c.requirements?`<div class="req">Requirements: ${esc(c.requirements)}</div>`:""}${c.filtered?`<div class="grey">Filtered out: ${esc(c.filtered)}</div>`:""}${c.reason!=null&&(tab==="skipped"||tab==="interesting")?`<div class="grey">${tab==="skipped"?"Skipped":"Saved"} ${esc(c.when)}${c.reason?": "+esc(c.reason):""}</div>`:""}
${c.fit_notes?`<div class="notes">Fit: ${esc(c.fit_notes)}</div>`:""}<details><summary>Description</summary><div class="desc">${c.description?mark(c.description,c.watch):"Not saved. Use the link above."}</div></details>
<div class="btns">${c.rows[0].link?`<button data-a="open" title="Open the job posting in a new tab">Open posting &#8599;<kbd>O</kbd></button>`:""}${act}</div></div>`}).join("");
$("#nav").innerHTML=`<button class="act" id="prev" ${start?"":"disabled"}>Previous 5 (P)</button><span>${start+1}-${start+data.cards.length} of ${data.total} ${tab==="review"?"left to review":"jobs"}</span><button class="act" id="next" ${start+data.cards.length<data.total?"":"disabled"}>Next 5 (N)</button>`;
$("#prev").onclick=cardPrev;$("#next").onclick=cardNext;
document.querySelectorAll(".card[data-i]").forEach(el=>{el.onclick=e=>{setFocus(+el.dataset.i,false);const b=e.target.closest("button");if(!b)return;if(b.dataset.a)act(+el.dataset.i,b.dataset.a);if(b.dataset.o)other(+el.dataset.i);if(b.dataset.r!==undefined)choose(+el.dataset.i,b.closest(".reasons").dataset.kind,b.dataset.r)};
el.querySelectorAll(".reasons input").forEach(inp=>inp.onkeydown=e=>{e.stopPropagation();const kind=inp.closest(".reasons").dataset.kind;if(e.key==="Enter")choose(+el.dataset.i,kind,inp.value.trim());if(e.key==="Escape"){inp.closest(".reasons").classList.remove("other")}})});setFocus(Math.min(focus,data.cards.length-1),false)}
function setFocus(i,scroll=true){focus=Math.max(0,i);document.querySelectorAll(".card[data-i]").forEach(c=>c.classList.toggle("focus",+c.dataset.i===focus));const el=document.querySelector(`.card[data-i="${focus}"]`);if(el&&scroll)el.scrollIntoView({block:"nearest",behavior:"smooth"})}
function keysOf(i,picked){const el=document.querySelector(`.card[data-i="${i}"]`),c=data.cards[i];if(picked&&c.rows.length>1)return[...el.querySelectorAll("input:checked")].map(x=>x.dataset.k);return c.rows.map(r=>r.key)}
async function act(i,a){const el=document.querySelector(`.card[data-i="${i}"]`);if(a==="open"){const c=data.cards[i],r=c&&(c.rows.find(x=>{const b=el&&el.querySelector(`input[data-k="${CSS.escape(x.key)}"]`);return b&&b.checked})||c.rows[0]);if(r&&r.link)window.open(r.link,"_blank","noopener");return}if(!el||el.classList.contains("done"))return;
if(a==="skip"||a==="interesting"){el.querySelectorAll(".reasons").forEach(r=>r.classList.toggle("on",r.dataset.kind===a));el.dataset.asking=a;return}
const all=keysOf(i,false);let st;if(a==="add"||a==="star"){const pick=keysOf(i,true);if(!pick.length){msg("Tick at least one location to add.");return}st=await api("/api/decide",{action:"add",keys:all,add:pick,star:a==="star"})}
else st=await api("/api/decide",{action:a,keys:all});done(el,st)}
function other(i){const el=document.querySelector(`.card[data-i="${i}"]`);const box=el.querySelector(`.reasons[data-kind="${el.dataset.asking||"skip"}"]`);box.classList.add("other");box.querySelector("input").focus()}
async function choose(i,kind,r){const el=document.querySelector(`.card[data-i="${i}"]`);delete el.dataset.asking;const st=await api("/api/decide",{action:kind,keys:keysOf(i,false),reason:r});done(el,st)}
async function done(el,st){el.classList.add("done");pend(st);const left=[...document.querySelectorAll(".card[data-i]")].filter(c=>!c.classList.contains("done"));
if(left.length){setFocus(+left[0].dataset.i);return}focus=0;await load();window.scrollTo({top:0,behavior:"smooth"})}
function days(v){const x=parseInt(v,10);return isNaN(x)?null:Math.max(0,x)}
async function settings(){const s=await api("/api/settings");$("#nav").innerHTML="";$("#list").innerHTML=`<div class="card set" id="scanbox"></div><div class="card set">
<label>Referral companies</label><textarea id="s_ref" rows="2">${esc(s.apply_referral||"")}</textarea>
<label>Top companies</label><textarea id="s_top" rows="4">${esc(s.apply_top||"")}</textarea><div class="hint">Comma-separated. These set each job's Group (a filter here, Apply Group in jobs.csv); they don't change the order. Every other company is Other.</div>
<label>Watch-out words</label><textarea id="s_watch" rows="3">${esc(s.review_watch_outs||"")}</textarea><div class="hint">Highlighted on each job (never hidden).</div>
<label>No-relocation wording</label><textarea id="s_relo" rows="2">${esc(s.review_no_relo||"")}</textarea><div class="hint">A job saying one of these is labeled "no relocation help" (never hidden).</div>
<label>Security-clearance wording</label><textarea id="s_clear" rows="2">${esc(s.review_clearance||"")}</textarea><div class="hint">A job saying one of these is labeled "security clearance" (never hidden). Hover the label to see the sentence.</div>
<label>Clear jobs you haven't decided on</label><div>Tier 4 after <input id="s_cfar" type="number" min="0" style="width:70px" value="${esc(s.review_clear_far??5)}"> days, everything else after <input id="s_cdays" type="number" min="0" style="width:70px" value="${esc(s.review_clear_days??20)}"> days</div><div class="hint">They move to Skipped (Show: Cleared), where Bring back returns them. Referral companies always get the longer limit. 0 = never.</div>
<label>Skip reasons</label><textarea id="s_reasons" rows="2">${esc(s.review_skip_reasons||"")}</textarea><div class="hint">Offered when you skip (keys 1-9). "Other" always lets you type one.</div>
<label>Interesting reasons</label><textarea id="s_ints" rows="2">${esc(s.review_interest_reasons||"")}</textarea><div class="hint">Offered when you mark a job Interesting (key I, then 1-9).</div>
<div class="btns"><button class="add" id="s_save">Save settings</button></div></div>`;
$("#s_save").onclick=async()=>{const st=await api("/api/settings",{apply_referral:$("#s_ref").value,apply_top:$("#s_top").value,review_watch_outs:$("#s_watch").value,review_no_relo:$("#s_relo").value,review_clearance:$("#s_clear").value,review_skip_reasons:$("#s_reasons").value,review_interest_reasons:$("#s_ints").value,review_clear_far:days($("#s_cfar").value),review_clear_days:days($("#s_cdays").value)});pend(st);const s2=await api("/api/settings");reasons=s2.reasons||[];ints=s2.ints||[];msg("Settings recorded; they go into the workbook with your next Save.")};renderScans()}
let scans=null,scanTimer=null;
const isRun=sc=>sc&&sc.catchup&&(sc.catchup.state==="running"||sc.catchup.state==="starting");
const when=x=>String(x||"").replace("T"," ").slice(0,16);
const nco=n=>`${n} compan${n===1?"y":"ies"}`;
function progress(sc){const c=sc.catchup||{},tot=c.company?1:sc.companies.length;return `Catching up${c.company?" on "+esc(c.company):""} (the last ${esc(c.days||sc.first_days)} days): ${Math.min(sc.progress.done||0,tot)} of ${nco(tot)} read${sc.progress.last?` · <span class="sub">${esc(sc.progress.last)}</span>`:""}. You'll get a notification when it's done; the new jobs appear on New matches.`}
async function getScans(){scans=await api("/api/scans");return scans}
function scansHTML(sc){const c=sc.catchup||{},run=isRun(sc);
const auto=sc.auto.available?`<label>Automatic daily scan</label><div><b>${sc.auto.on?"On":"Off"}</b> <button class="act" id="s_auto">${sc.auto.on?"Turn off":"Turn on"}</button></div><div class="hint">Scans every active company once a day, from 6:30 am. If your Mac is asleep or the tracker is open in Excel, it tries again each hour until 9:30 pm. ${sc.auto.last_done?`Last automatic scan: ${esc(sc.auto.last_done)}${sc.auto.last_found!=null?` (${esc(sc.auto.last_found)} new)`:""}. `:""}The first time it runs, macOS may ask whether Python can open this folder: click Allow.</div>`:"";
const last=sc.last_scan?`Last scan: ${esc(sc.last_scan)}${sc.days_since?` (${sc.days_since} day${sc.days_since>1?"s":""} ago)`:" (today)"}.`:"No scan yet.";
const line=run?`<div class="nudge">${progress(sc)}</div>`:c.state==="done"?`<div class="hint">Last catch-up, ${esc(when(c.finished))}: ${esc(c.found)} new match(es), ${esc(c.best)} in Tier 1-2.</div>`:c.state==="error"?`<div class="hint">The last catch-up didn't finish: ${esc(c.message||"")}.</div>`:"";
return `<h3 style="margin:0 0 6px">Scans</h3>${auto}<label>Catch up on the last ${sc.first_days} days</label><div><select id="s_cuco"><option value="">All companies</option>${sc.companies.map(x=>`<option>${esc(x)}</option>`).join("")}</select> <button class="act" id="s_cu" ${run||sc.running?"disabled":""}>Catch up</button>${sc.running&&!run?` <span class="sub">(a scan is running)</span>`:""}</div><div class="hint">Checks postings from the last ${sc.first_days} days that are still open, with your current settings. Use it after changing keywords, skip words or places, or after a long break. Jobs you've already been shown, skipped or saved aren't repeated. ${last} It runs in the background: keep the tracker closed in Excel until it's done.</div>${line}`}
async function renderScans(){const sc=await getScans(),B=$("#scanbox");if(!B||tab!=="settings")return;B.innerHTML=scansHTML(sc);
if($("#s_auto"))$("#s_auto").onclick=async()=>{$("#s_auto").disabled=true;const r=await api("/api/autoscan",{on:!sc.auto.on});msg(r.message||"");renderScans()};
$("#s_cu").onclick=async()=>{$("#s_cu").disabled=true;const r=await api("/api/catchup",{company:$("#s_cuco").value});msg(r.ok?"Catch-up started. You'll get a notification when it's done; the new jobs appear on New matches.":r.message);renderScans()};
clearTimeout(scanTimer);if(isRun(sc))scanTimer=setTimeout(renderScans,4000)}
async function breakNote(){if(!scans||isRun(scans))await getScans();const sc=scans,run=isRun(sc);let t="",key="";
if(run)t=progress(sc);
else if(sc.gap){t=`A scan on ${esc(sc.gap.date)} came after a long break, so postings older than ${esc(sc.gap.days)} days weren't checked at ${nco(sc.gap.companies)}.`;key="gap "+sc.gap.date}
else if(sc.days_since!=null&&sc.days_since>sc.cap){t=`The last scan was ${sc.days_since} days ago, so newer postings haven't been checked.`;key="since "+sc.last_scan}
if(!t||(key&&store.get("jt_break_ok","")===key))return;
$("#nudge").insertAdjacentHTML("afterbegin",`<div class="nudge" id="bnote">${t}${run?"":`<button class="act" id="bcu">Catch up on the last ${sc.first_days} days</button><button class="act" id="bok">OK</button>`}</div>`);
if($("#bcu"))$("#bcu").onclick=async()=>{$("#bcu").disabled=true;const r=await api("/api/catchup",{company:""});scans=null;msg(r.ok?"Catch-up started. You'll get a notification when it's done; the new jobs appear here.":r.message);load()};
if($("#bok"))$("#bok").onclick=()=>{store.set("jt_break_ok",key);$("#bnote").remove()}}
document.querySelectorAll(".tabs button").forEach(b=>b.onclick=()=>{document.querySelectorAll(".tabs button").forEach(x=>x.classList.toggle("on",x===b));tab=b.dataset.t;page=0;start=0;focus=0;load()});
if($("#resumes"))$("#resumes").onclick=async e=>{e.preventDefault();const w=window.open("about:blank","_blank");const r=await api("/api/open-resumes",{});
if(r.state==="running"){if(w)w.location.href=r.url;else window.open(r.url,"_blank")}else{if(w)w.close();msg(r.message)}};
$("#addjob").onclick=()=>{const b=$("#addbox");b.hidden=!b.hidden;if(!b.hidden){window.scrollTo({top:0});$("#a_url").focus()}};
$("#a_close").onclick=()=>{$("#addbox").hidden=true};
$("#a_go").onclick=async()=>{const m=$("#a_msg"),go=$("#a_go");m.className="";m.textContent="Reading the posting...";go.disabled=true;
try{const r=await api("/api/add-job",{url:$("#a_url").value.trim(),text:$("#a_text").value,title:$("#a_title").value,company:$("#a_co").value,star:$("#a_star").checked});
m.className=r.ok?"good":"bad";m.textContent=r.message||r.error||"";if(r.need==="text")$("#a_text").focus();if(r.need==="title")$("#a_title").focus();if(r.need==="company")$("#a_co").focus();
if(r.ok){["#a_url","#a_text","#a_title","#a_co"].forEach(s=>$(s).value="");$("#a_star").checked=false}}catch(e){m.className="bad";m.textContent="Couldn't reach My Job Board. Is its Terminal window still open?"}go.disabled=false};
$("#save").onclick=async()=>{if(await save(false)){const t=$("#msg").textContent;await load();msg(t)}};$("#quit").onclick=()=>save(true);
document.addEventListener("keydown",e=>{if(tab==="list"){listKey(e);return}if(!data||!data.cards||tab==="settings"||e.metaKey||e.ctrlKey||e.target.matches("input,textarea"))return;const k=e.key.toLowerCase();const el=document.querySelector(`.card[data-i="${focus}"]`);
if(el&&el.dataset.asking){const kind=el.dataset.asking,list=kind==="skip"?reasons:ints;if(/^[1-9]$/.test(k)&&list[+k-1]){choose(focus,kind,list[+k-1]);e.preventDefault()}else if(k==="o"){other(focus);e.preventDefault()}else if(k==="enter"){choose(focus,kind,"");e.preventDefault()}else if(k==="escape"){delete el.dataset.asking;el.querySelectorAll(".reasons").forEach(r=>r.classList.remove("on"))}return}
if(k==="o")act(focus,"open");else if(k==="a")act(focus,"add");else if(k==="t")act(focus,"star");else if(k==="s")act(focus,"skip");else if(k==="i")act(focus,"interesting");else if(k==="l")act(focus,"later");else if(k==="j")setFocus(Math.min(focus+1,data.cards.length-1));else if(k==="k")setFocus(focus-1);
else if(k==="f"&&$("#fbox")){const d=$("#fbox");d.open=!d.open}
else if(k==="e"&&el){const d=el.querySelector("details:not(#fbox)");d.open=!d.open}else if(k==="n"&&$("#next")&&!$("#next").disabled){cardNext()}else if(k==="p"&&start){cardPrev()}});
const HELP0=$("#help").innerHTML;
function setHelp(){$("#help").innerHTML=tab==="list"?"My list is the To Apply tab of your tracker. <b>Sort</b>: top picks (&#9733;) then Fit, then freshest (the apply order: the same as jobs.csv's Apply Rank, what the Resume Builder goes by), referrals first, or last added. <b>Group</b> filters to Referral, Top or Other companies. <b>Top pick</b> moves a job to the top; <b>Applied</b> moves it to Applied; <b>Not interested</b> or <b>Job closed / expired</b> takes it off (to the Closed tab); <b>Open posting</b> opens the job's page; <b>Copy posting</b> copies the full posting to paste into ChatGPT or Claude. <b>N/P</b> next/previous 5.<br>Changes go into the workbook when you press <b>Save</b> or <b>Done</b>.":HELP0}
const LFL={tier:["Tier",["1","2","u","3","4"],{u:"? (unclear)"}],grp:["Group",["Referral","Top","Other"],{}],role:["Role",null,{}],track:TRACK};
let lwhich="todo",lall=store.get("jt_lall",false),lf={},lq="",lsort=store.get("jt_lsort","fit");
const LSORTS=[["fit","Top picks, then Fit"],["referral","Referrals first"],["added","Last added"],["years","Fewest years"]];if(!LSORTS.some(x=>x[0]===lsort))lsort="fit";
function lquery(){let q=`which=${lwhich}&page=${page}&all=${lall?1:0}&sort=${lsort}`;for(const k in LFL)if(lf[k]&&lf[k].length)q+=`&${k}=${encodeURIComponent(lf[k].join(","))}`;if(lq)q+=`&q=${encodeURIComponent(lq)}`;return q}
async function loadList(){const my=++seq;const d=await api(`/api/list?${lquery()}`);if(my!==seq)return;data=d;if(data.error){msg(data.error);return}if(!data.jobs.length&&page>0){page--;return loadList()}pend(data);keepInput("#lq",renderListBar);renderList()}
function renderListBar(){const c=data.counts||{},T=data.totals||{};
const chips=Object.keys(LFL).map(k=>{let vals=LFL[k][1];const have=c[k]||{};if(!vals)vals=Object.keys(have).sort((a,b)=>have[b]-have[a]);const sel=lf[k]||[];vals=vals.filter(v=>have[v]||sel.includes(v));if(!vals.length)return"";
return `<div class="frow"><b>${LFL[k][0]}</b>${vals.map(v=>`<button class="fc${sel.includes(v)?" on":""}${have[v]?"":" zero"}" data-lf="${k}" data-v="${esc(v)}">${esc(LFL[k][2][v]??v)}<span>(${have[v]||0})</span></button>`).join("")}</div>`}).join("");
$("#filters").innerHTML=`<div id="lbox"><div class="frow"><b>Show</b><button class="fc${lwhich==="todo"?" on":""}" data-w="todo">To apply<span>(${T.todo??0})</span></button><button class="fc${lwhich==="applied"?" on":""}" data-w="applied">Applied<span>(${T.applied??0})</span></button><span class="gap"></span><button class="fc${lall?"":" on"}" data-all="0">5 at a time</button><button class="fc${lall?" on":""}" data-all="1">Show all</button></div>${lwhich==="todo"?`<div class="frow"><b>Sort</b>${LSORTS.map(([k,l])=>`<button class="fc${lsort===k?" on":""}" data-ls="${k}" title="${k==="fit"?"The apply order: the same as jobs.csv's Apply Rank, what the Resume Builder goes by":k==="referral"?"Jobs at your referral companies first, then the rest; each part in the apply order":k==="years"?"Fewest years asked first (not stated last); each step in the apply order":""}">${l}</button>`).join("")}</div>`:""}${chips}<div class="frow"><b>Search</b><input id="lq" placeholder="company, title, place or notes" value="${esc(lq)}"></div></div>`;
$("#nudge").innerHTML="";const B=$("#lbox");
B.querySelectorAll("[data-w]").forEach(b=>b.onclick=()=>{lwhich=b.dataset.w;page=0;loadList()});
B.querySelectorAll("[data-ls]").forEach(b=>b.onclick=()=>{lsort=b.dataset.ls;store.set("jt_lsort",lsort);page=0;loadList()});
B.querySelectorAll("[data-all]").forEach(b=>b.onclick=()=>{lall=b.dataset.all==="1";store.set("jt_lall",lall);page=0;loadList()});
B.querySelectorAll("[data-lf]").forEach(b=>b.onclick=()=>{const k=b.dataset.lf,v=b.dataset.v;const s=new Set(lf[k]||[]);s.has(v)?s.delete(v):s.add(v);lf[k]=[...s];page=0;loadList()});
let tmr;$("#lq").oninput=e=>{clearTimeout(tmr);tmr=setTimeout(()=>{lq=$("#lq").value.trim();page=0;loadList()},350)}}
const OUT=`<button class="skip" data-l="remove!" title="Not for you: it leaves My list (saved as Skipped on the Closed tab)">Not interested</button><button data-l="closed" title="The posting is closed or expired: it leaves My list (saved as Expired on the Closed tab)">Job closed / expired</button>`;
function openBtn(j){return j.link?`<button data-l="open" title="Open the job posting in a new tab">Open posting &#8599;</button>`:""}
function lbtns(j){if(lwhich==="applied")return `${j.status==="Applied"?`<button data-l="unapply" title="Marked applied by mistake? Move it back to To apply">Not applied</button>`:`<span class="g">${esc(j.status||"")}</span>`}${openBtn(j)}<button data-l="copy">Copy posting</button>`;
return `<button class="star${j.top?" on":""}" data-l="${j.top?"unstar":"star"}" title="${j.top?"Make it a regular job again":"Move it to the top of My list"}">${j.top?"Not a top pick":"&#9733; Top pick"}</button><button class="add" data-l="applied">Applied</button>${OUT}${openBtn(j)}<button data-l="copy" title="Copy the full posting, to paste into ChatGPT or Claude">Copy posting</button>`}
function flags(j){return (j.labels||[]).map(f=>`<span class="g lcbad" title="${esc(f[1])}">${esc(f[0])}</span>`).join("")+(j.resume?`<span class="g rb" title="A resume was made for it in the Resume Builder, but it isn't marked Submitted there">Resume built</span>`:"")+(j.same_as?`<span class="g lcbad" title="A different posting with the same title at this company: you applied to #${esc(j.same_as)}">Same title as #${esc(j.same_as)} (applied)</span>`:"")}
function jtitle(j){return j.link?`<a href="${esc(j.link)}" target="_blank" rel="noopener">${esc(j.title)}</a>`:esc(j.title)}
function renderList(){const L=$("#list"),N=$("#nav");if(!data.jobs.length){L.innerHTML=`<p class="help">${lwhich==="applied"?"No applied jobs here yet.":(data.totals.todo?"No jobs with these filters.":"Nothing on My list yet. Add jobs from New matches, or with + Add a job.")}</p>`;N.innerHTML="";return}
if(lall){L.innerHTML=`<table class="ltab"><thead><tr><th></th><th>Company</th><th>Job</th><th>Fit</th><th>Tier</th><th>${lwhich==="applied"?"Applied":(lsort==="added"?"Added":lsort==="years"?"Years":"Posted")}</th><th></th></tr></thead><tbody>${data.jobs.map(j=>`<tr data-id="${esc(j.id)}"><td>${lwhich==="todo"?`<button class="tpb${j.top?" on":""}" data-l="${j.top?"unstar":"star"}" title="${j.top?"Top pick (click to make it a regular job)":"Make it a top pick"}">${j.top?"&#9733;":"&#9734;"}</button>`:""}</td><td>${esc(j.company)}</td><td>${jtitle(j)}<div class="sub">${esc(j.location||"")}${j.pay?" · "+esc(j.pay):""} ${flags(j)}</div></td><td>${j.fit??"?"}</td><td>${esc(j.tier)}</td><td>${esc(lwhich==="applied"?(j.applied||""):(lsort==="added"?(j.added||"?"):lsort==="years"?(j.years??"not stated"):(j.posted||"?")))}</td><td class="rb">${lwhich==="applied"?(j.status==="Applied"?`<button data-l="unapply">Not applied</button>`:`<span class="sub">${esc(j.status||"")}</span> `):`<button data-l="applied">Applied</button>${OUT}`}${j.link?`<button data-l="open" title="Open the job posting">Open &#8599;</button>`:""}<button data-l="copy">Copy</button></td></tr>`).join("")}</tbody></table>`;
N.innerHTML=`<span>${data.total} job(s)</span>`;return}
L.innerHTML=data.jobs.map(j=>`<div class="card" data-id="${esc(j.id)}"><div class="top">${j.top?`<span class="g tp">&#9733; Top pick</span>`:""}<span class="co">${esc(j.company)}</span><span class="g ${esc(j.group)}">${esc(j.group)}</span>${j.role?`<span class="g">${esc(j.role)}</span>`:""}${j.link_check?`<span class="g${/^Closed|closed once/.test(j.link_check)?" lcbad":""}">Link: ${esc(j.link_check)}</span>`:""}${flags(j)}</div>
<div class="ti">${jtitle(j)}</div><div class="facts"><span>Fit <b>${j.fit??"?"}</b>/10</span><span>Pay <b>${esc(j.pay||"not listed")}</b></span><span>${esc(j.location||"?")} · Tier <b>${esc(j.tier)}</b></span><span>Posted <b>${j.posted?esc(j.posted)+(j.ago!=null?" ("+j.ago+"d ago)":""):"?"}</b></span>${j.deadline?`<span>Deadline <b>${esc(j.deadline)}</b></span>`:""}<span>Years <b>${esc(j.years??"not stated")}</b></span>${j.applied?`<span>Applied <b>${esc(j.applied)}</b></span>`:""}${j.added?`<span>Added <b>${esc(j.added)}</b></span>`:""}</div>
${j.notes?`<div class="notes">Notes: ${esc(j.notes)}</div>`:""}${j.fit_notes?`<div class="notes">Fit: ${esc(j.fit_notes)}</div>`:""}<details><summary>Description</summary><div class="desc">${j.description?esc(j.description):"Not saved. Use the link above."}</div></details>
<div class="btns">${lbtns(j)}</div></div>`).join("");
const pages=Math.ceil(data.total/5);N.innerHTML=`<button class="act" id="prev" ${page?"":"disabled"}>Previous 5 (P)</button><span>${page*5+1}-${Math.min(data.total,page*5+5)} of ${data.total} jobs</span><button class="act" id="next" ${page+1<pages?"":"disabled"}>Next 5 (N)</button>`;
$("#prev").onclick=()=>{page--;loadList()};$("#next").onclick=()=>{page++;loadList()}}
function listKey(e){if(e.metaKey||e.ctrlKey||e.target.matches("input,textarea"))return;const k=e.key.toLowerCase();if(k==="n"&&$("#next")&&!$("#next").disabled){page++;loadList()}else if(k==="p"&&page){page--;loadList()}}
function undoMsg(t,id,kind){const m=$("#msg");m.innerHTML=esc(t)+` <button class="act" id="undo">Undo</button>`;m.style.display="block";$("#undo").onclick=async()=>{const st=await api("/api/list-act",{id,action:"undo",kind});pend(st);msg("");loadList()}}
async function copyPosting(id){const get=()=>api(`/api/posting?id=${encodeURIComponent(id)}`).then(r=>r.text||"");
try{if(window.ClipboardItem&&navigator.clipboard&&navigator.clipboard.write){await navigator.clipboard.write([new ClipboardItem({"text/plain":get().then(t=>new Blob([t],{type:"text/plain"}))})])}else{await navigator.clipboard.writeText(await get())}
msg("Posting copied. Paste it into ChatGPT, Claude or your notes to tailor your resume.")}catch(e){const t=await get();const m=$("#msg");m.innerHTML=`Couldn't copy it automatically. Press Cmd+C now (the text is selected):<textarea id="cpy" rows="6" style="width:100%">${esc(t)}</textarea>`;m.style.display="block";const a=$("#cpy");a.focus();a.select()}}
$("#list").addEventListener("click",async e=>{if(tab!=="list")return;const b=e.target.closest("button[data-l]");if(!b)return;const el=b.closest("[data-id]");const id=el.dataset.id,a=b.dataset.l;
if(a==="copy")return copyPosting(id);if(a==="open"){const jj=data.jobs.find(x=>String(x.id)===String(id));if(jj&&jj.link)window.open(jj.link,"_blank","noopener");return}
const act=a==="remove!"?"remove":a;const j=data.jobs.find(x=>String(x.id)===String(id))||{};const st=await api("/api/list-act",{id,action:act});if(st.error){msg(st.error);return}pend(st);await loadList();
const what={applied:"Marked applied",remove:"Removed (not interested)",closed:"Removed (job closed)",unapply:"Moved back to To apply",star:"Top pick",unstar:"No longer a top pick"}[act];
undoMsg(`${what}: ${j.title} @ ${j.company}.`,id,(act==="star"||act==="unstar")?"star":"status")});
setInterval(async()=>{const st=await api("/api/status");if(data)pend(st)},15000);
api("/api/settings").then(s=>{reasons=s.reasons||[];ints=s.ints||[];load()});
</script></body></html>"""


def main():
    port = 8765
    for p in range(8765, 8785):
        try:
            srv = HTTPServer(("127.0.0.1", p), Handler)
            port = p
            break
        except OSError:
            continue
    else:
        sys.exit("No free local port for My Job Board.")
    url = f"http://127.0.0.1:{port}/"
    print(f"  My Job Board: {url}")
    print("  It opened in your browser. Keep this window open while you review; close it (or press Ctrl+C) when done.")
    if load_pending()["decisions"] and not excel_open():
        print("  Saving decisions left from last time...")
        print("  " + apply_now().get("message", ""))
    threading.Timer(0.5, lambda: webbrowser.open(url)).start()

    def stop(*_):
        raise KeyboardInterrupt  # closing the Terminal window or Ctrl+C: save, then quit
    for sig in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig, stop)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    p = load_pending()
    if p["decisions"] or p["settings"]:
        if excel_open():
            say(f"\n  {len(p['decisions'])} decision(s) are kept in app/review_pending.json; they go into the workbook "
                f"the next time you open the My Job Board with Excel closed.")
        else:
            say("\n  Saving your decisions to the workbook...")
            say("  " + apply_now().get("message", ""))
    say("  My Job Board closed.")


def say(text: str):
    """Print, but never fail when the Terminal window is already gone."""
    try:
        print(text, flush=True)
    except OSError:
        pass


if __name__ == "__main__":
    main()
