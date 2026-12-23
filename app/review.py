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
from urllib.parse import parse_qs, urlencode, urlparse

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

import common  # noqa: E402
import email_review  # noqa: E402
import kept_texts  # noqa: E402
import posting_days  # noqa: E402
import safe_save  # noqa: E402
import sheets  # noqa: E402
from apply import ApplyRules, years_number, _date as apply_date  # noqa: E402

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
    safe_save.write_text(PENDING, json.dumps(p, indent=1, default=str))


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
                    json.dumps({k: _plain(v) for k, v in row.items() if k != "description"}, default=str)])
    if action not in kept_texts.SKIP_ACTIONS:
        try:  # keep the posting's text for good (the cache forgets it after 30 days); never blocks a decision
            text = row.get("description") or (_cache().get(row.get("link")) or {}).get("t")
            kept_texts.keep(row.get("key"), row.get("link"), text, row.get("company"), row.get("title"))
        except Exception:
            pass


def backfill_texts(jobs=()) -> int:
    """Keep the text of jobs decided before texts were kept (or whose save failed). Never raises."""
    try:
        return kept_texts.backfill(read_decisions(), jobs)
    except Exception:
        return 0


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
    safe_save.write_text(CLEARED, json.dumps(st, indent=1))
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
        if r.get("deadline") in (None, "") and not r.get("_dl_read") and show not in ("skipped", "interesting"):
            desc = (cache.get(r.get("link")) or {}).get("t")  # rows found before deadlines were read (once each)
            r["deadline"] = watcher.deadline_of(r.get("link"), desc, r.get("posted"), r.get("found")) if desc else None
            r["_dl_read"] = True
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
        elif sort == "due":  # an upcoming deadline first, soonest on top; then the rest in your apply order
            k = (due_key(g[0].get("deadline")), k)
        # short-window jobs go on top whatever the order (in "My order" and "Due soonest" they already are)
        short = rules.is_short(g[0].get("posted") or g[0].get("found"), g[0].get("deadline"))
        out.append((later, (0 if short else 1,) + (k if isinstance(k, tuple) else (k,)), g))
    out.sort(key=lambda x: (x[0], x[1]))
    keep, counts = apply_filters([g for _, _, g in out], f)
    return s, keep, counts


def days_left(deadline):
    """Days until the deadline (0 = today), or None when there's no deadline."""
    d = apply_date(deadline)
    return (d - dt.date.today()).days if d else None


def due_key(deadline) -> tuple:
    """"Due soonest": an upcoming deadline first, soonest on top; past or no deadline after."""
    n = days_left(deadline)
    return (0, n) if n is not None and n >= 0 else (1, 0)


def deadline_json(posted, deadline, rules) -> dict:
    d = apply_date(deadline)
    return {"deadline": d.isoformat() if d else None, "days_left": days_left(d),
            "short": bool(d) and rules.is_short(posted, d)}


def open_json(company, posted, deadline, rules) -> dict:
    """How long this company's postings usually stay open, and whether they often close fast (posting_days.py)."""
    try:
        return posting_days.for_job(posting_days.current(int(rules.short_days or 7)), company, apply_date(posted),
                                    apply_date(deadline), rules.short_days)
    except Exception:  # only informs: never in the way of a card
        return {"open_days": None, "open_more": False, "fast": None}


def open_table(s: dict, rules) -> dict:
    """Settings > How long postings stay open: every active company, fastest first; not enough data last."""
    import watcher
    short = int(rules.short_days or 7)
    try:
        if not scan_running():  # the first time: from what's already saved (a scan does it itself)
            posting_days.ensure_seeded(_VIEW["rows"], read_decisions())
        stats = posting_days.current(short)
    except Exception:
        stats = {}
    names = sorted({str(w.get("company") or "").strip() for w in _VIEW["wl"] if watcher.is_active(w)} - {""},
                   key=str.lower)
    none = {"days": None, "more": False, "fast": 0, "watched": 0, "closed": 0, "rough": False, "enough": False}
    rows = [{"company": n, **(stats.get(n) or none)} for n in names]
    rows.sort(key=lambda r: (not r["enough"], r["more"], r["days"] or 0, -r["fast"]) if r["enough"]
              else (True, False, -r["watched"], 0))
    return {"days": short, "rows": rows, "min_watched": posting_days.MIN_WATCHED, "min_closed": posting_days.MIN_CLOSED}


def card_json(g: list, s: dict) -> dict:
    import scoring
    cache = _cache()
    first = g[0]
    desc = (cache.get(first.get("link")) or {}).get("t") or ""
    if not desc and first.get("_reason") is not None:  # Skipped / Interesting: the text kept with your decision
        desc = kept_texts.text_for(first.get("key"), first.get("link")) or ""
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
        **deadline_json(first.get("posted") or first.get("found"), first.get("deadline"), ApplyRules(s, _VIEW.get("wl") or [])),
        **open_json(first.get("company"), first.get("posted") or first.get("found"), first.get("deadline"),
                    ApplyRules(s, _VIEW.get("wl") or [])),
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
    elif sort == "due":  # an upcoming deadline first, soonest on top; then the rest in the apply order
        jobs.sort(key=lambda j: (due_key(j.get("deadline")), rules.job_key(j)))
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
           "posted": posted.isoformat() if posted else None, "ago": _days_ago(posted),
           **deadline_json(j.get("posted") or j.get("date_added"), j.get("deadline"), rules),
           **open_json(j.get("company"), j.get("posted") or j.get("date_added"), j.get("deadline"), rules),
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
            log_decision(action, "My list", dict(row, description=j.get("description")))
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
                answered = 0
                if any(d["action"] == "Email" for d in p["decisions"]):
                    board = email_review.load()
                    answered = email_review.apply(tr, board)
                    email_review.refresh(board, tr.jobs)  # what you just saved can settle the ones still waiting
                for d in p["decisions"]:  # Top pick: star the job now that it's on My list
                    if d["action"] == "Add" and d.get("star"):
                        link = str((by.get(d["key"]) or d["row"]).get("link") or "")
                        j = tr.find_by_link(link) if link else None
                        if j is not None:
                            common.set_star(j)
                            starred += 1
                tr.save()
                if answered:
                    email_review.save(board)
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
            if answered:
                msg += f" {answered} email answer(s) saved to your jobs."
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
    s, rules, _ = view()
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
            "days_since": (dt.date.today() - last).days if last else None, "gap": ws.get("gap"),
            "open": open_table(s, rules)}


def status() -> dict:
    p = load_pending()
    return {"pending": len(p["decisions"]) + (1 if p["settings"] else 0), "excel": excel_open(),
            "adds": sum(1 for d in p["decisions"] if d["action"] == "Add"),
            "emails": len(email_review.waiting(email_review.load()))}


# ------------------------------------------------------------------ emails (Check Email's questions)
def _job_brief(j) -> dict:
    """A job as a choice on the Emails tab, with what tells it apart from a job of the same name."""
    d = common.to_date(j.get("date_applied"))
    loc = re.sub(r",?\s*(United States|USA|US)$", "", str(j.get("location") or "").strip())
    loc = re.sub(r"\s*\((US|USA)\)", "", loc)
    link = str(j.get("link") or "")
    try:
        ref = common.job_ref(link, str(j.get("description") or "")) or ""
    except Exception:
        ref = ""
    pay = common.fmt_pay(j.get("pay_min"), j.get("pay_max"), j.get("pay_unit")) if j.get("pay_min") else ""
    title = j.get("title") or ""
    if not title:  # added from an email that never named it: show that email's subject instead
        first = (str(j.get("email_log") or "").strip().splitlines() or [""])[-1]
        first = re.sub(r"^\d{4}-\d\d-\d\d [^:]*: ", "", first)
        title = f'(no title; email: "{first}")' if first else "(no title)"
    return {"id": str(j.get("id")), "company": j.get("company") or "", "title": title,
            "status": j.get("status") or "", "applied": d.isoformat() if isinstance(d, dt.date) else "",
            "location": loc[:60], "city": loc.split(",")[0].strip(), "ref": ref, "pay": pay,
            "link": link if link.startswith("http") else ""}


def _said(it) -> dict:
    """What an email names (company, title, requisition ID), and where to look the job up."""
    import email_match
    m = email_review.as_mail(it)
    company = it.get("company") or re.sub(r"\s*@.*$", "", it.get("from_name") or "").strip()
    title, ref = email_match.title_in(m["subject"], m["body"], company), email_match.ref_in(m)
    out = {"company": company, "title": title, "ref": ref, "search": "", "where": ""}
    if not (ref or title):
        return out
    core = email_match.core_name(company)
    site = next((str(w.get("url") or "").split("?")[0] for w in _VIEW.get("wl") or []
                 if core and email_match.core_name(w.get("company")) == core and "myworkdayjobs.com" in str(w.get("url"))), "")
    if site:
        return {**out, "search": f"{site}?{urlencode({'q': ref or title})}", "where": f"{company}'s job site"}
    q = " ".join(x for x in (f'"{company}"' if company else "", title, ref, "job") if x)
    return {**out, "search": "https://www.google.com/search?" + urlencode({"q": q}), "where": "the web"}


def _twins(options) -> list:
    """Ids of guesses nothing on the tracker tells apart (same title and date, no requisition ID or link)."""
    groups = {}
    for o in options:
        if o["title"] and not o["ref"] and not o["link"] and o["status"] != "Rejected":
            groups.setdefault((_norm_title(o["title"]), o["applied"]), []).append(o["id"])
    return max((g for g in groups.values() if len(g) > 1), key=len, default=[])


def emails_json() -> dict:
    """The Emails tab: emails waiting for your answer, and recent ones matched by themselves."""
    import email_match
    view()
    jobs = _VIEW.get("jobs") or []
    by = {str(j.get("id")): j for j in jobs}
    d = email_review.load()

    def item(it):
        core = {email_match.core_name(it.get("company"))} | {email_match.core_name(by[o].get("company"))
                                                            for o in it.get("options", []) if o in by}
        core.discard("")
        same = [j for j in jobs if email_match.core_name(j.get("company")) in core
                and (j.get("applied") == "Yes" or str(j.get("id")) in it.get("options", []))]
        same.sort(key=lambda j: str(j.get("date_applied") or ""), reverse=True)
        keep = {k: it.get(k) for k in ("id", "kind", "date", "from_name", "from_addr", "subject", "cat", "snippet",
                                       "link", "company", "why", "what", "answer", "saved", "hints", "by_why")}
        options = [_job_brief(by[o]) for o in it.get("options", []) if o in by]
        return {**keep, "job": _job_brief(by[it["job"]]) if it.get("job") in by else None,
                "options": options, "twins": _twins(options), "said": _said(it), "new": it.get("new"),
                "company_jobs": [_job_brief(j) for j in same],
                "picked": _job_brief(by[it["answer"]]) if it.get("answer") in by else None}
    items = sorted(d["items"].values(), key=lambda it: it["date"], reverse=True)
    cutoff = (dt.date.today() - dt.timedelta(days=30)).isoformat()
    ask = [item(it) for it in items if it["kind"] == "ask" and not it.get("saved")]
    auto = [item(it) for it in items if it["kind"] == "auto" and it["date"] >= cutoff]
    applied = sorted((j for j in jobs if j.get("applied") == "Yes"),
                     key=lambda j: (str(j.get("company") or "").lower(), str(j.get("title") or "").lower()))
    st = dict(d["stats"], matched=sum(1 for it in d["items"].values() if it["kind"] == "auto"))
    return {**status(), "ask": ask, "auto": auto, "stats": st, "all_jobs": [_job_brief(j) for j in applied]}


def email_answer(body: dict) -> dict:
    """Your answer to an email: which job it's about ('none' = not a job you track; null = take it back). Written to
    the workbook with Save, like your other decisions."""
    iid, job = str(body.get("id") or ""), body.get("job")
    with LOCK:
        d = email_review.load()
        if iid not in d["items"]:
            return {**status(), "error": "That email isn't on the list any more. Reload the page."}
        if d["items"][iid].get("saved"):
            return {**status(), "error": "That answer is already in the workbook."}
        new = None
        if job == "new":
            new = {k: str((body.get("new") or {}).get(k) or "").strip()[:200] for k in ("company", "title", "ref", "applied")}
            if not new["company"] or not new["title"]:
                return {**status(), "error": "Fill in the company and the job title first."}
            try:
                day = dt.date.fromisoformat(new["applied"]) if new["applied"] else None
            except ValueError:
                return {**status(), "error": "That date doesn't look right."}
            if day and day > dt.date.fromisoformat(d["items"][iid]["date"]):
                return {**status(), "error": "The date you applied is after this email. Check it, or leave it empty."}
        done = email_review.answer(d, iid, None if job is None else str(job), new)
        email_review.save(d)
        p = load_pending()
        key = f"email:{iid}"
        p["decisions"] = [x for x in p["decisions"] if x["key"] != key]
        if job is not None:
            p["decisions"].append({"key": key, "action": "Email", "reason": "", "id": iid, "row": {}})
        save_pending(p)
    return {**status(), "also": len(done) - 1}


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
                page = web_file("board.html")
                if not RESUMES_CMD.parent.exists():
                    page = page.replace(RESUMES_LINK, "")
                return self._send(page, "text/html")
            if u.path in ("/board.css", "/board.js"):
                return self._send(web_file(u.path[1:]), WEB_TYPES[Path(u.path).suffix])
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
                kept = kept_texts.counts(read_decisions()) if q.get("show") == "skipped" else None
                return self._send({**status(), "total": len(all_cards), "kept": kept, "start": start, "wrapped": wrapped,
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
            if u.path == "/api/emails":
                return self._send(emails_json())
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
            if self.path == "/api/email-answer":
                return self._send(email_answer(body))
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


WEB = APP / "web"  # My Job Board's page: board.html (markup), board.css (look), board.js (everything it does)
WEB_TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}


def web_file(name: str) -> str:
    return (WEB / name).read_text(encoding="utf-8")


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
    threading.Thread(target=lambda: backfill_texts(view() and _VIEW.get("jobs")), daemon=True).start()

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
