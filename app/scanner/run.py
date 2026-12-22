"""The scan: read the Watchlist companies' job sites, keep the new postings that match you, put them on New Matches.

run() is the whole of it, one named step after another; Scan holds what the steps share."""
from __future__ import annotations

import datetime as dt
import json
import re
import time

import requests
from requests import ConnectionError as NetError, Timeout

import geo
import posting_days
from common import num, split_list, to_date, today
from scanner import net, new_matches, postings
from scanner.detect import detect, discover
from scanner.filters import _max_tier, area_hit, is_active, matches, parse_keywords, title_ok, unclear_place, where_summary
from scanner.net import (CANCEL, COMPANY_MINUTES, CTX, CUT_SHORT, DEBUG_DIR, FETCH_NOTE, NotJobData, OVERTIME_NOTE,
                         OverTime, _sys_slot)
from scanner.parse import _iso
from scanner.records import _tried, load_state, save_state, unfinished_today, write_skipped, write_titles
from scanner.sites import FETCH, SOURCES
from scoring import keyword_score, kw_lists, role_of, track_of

SEARCH_TERMS_MAX = 60  # search terms used on systems that support search (all of yours, in practice)
PARALLEL = 4          # companies read at the same time (each site is still read one request at a time)
MIN_WINDOW = 3  # daily scans overlap by at least a couple of days; the weekly keyword pass looks back the full window
RETRY_PAUSE = 45  # seconds to wait before trying failed companies once more
KEYWORD_PASS_DAYS = 7  # Workday/Apple/Google: keyword searches on top of the newest-first read, once a week
ORDER_CHECK_DAYS = 30  # Workday: each board is read to the end this often, to see whether it's in date order


def first_days(s) -> int:
    """Settings > Watch: first scan looks back (days): a company's first scan, and Catch up. Default 60."""
    return max(MIN_WINDOW, int(num(s.get("watch_first_days"), 60)))


def window_for(w, s):
    """(days to look back, gap note). First scan: Watch: first scan looks back (60). Later: days since the last scan
    + 2, between 7 and the scan window (14)."""
    cap = int(num(s.get("watch_days"), 14))
    last = to_date(w.get("checked"))
    if not isinstance(last, dt.date):
        return first_days(s), ""
    gap = max(0, (today() - last).days)
    if gap + 2 > cap:
        return cap, f" (gap: last scanned {gap} days ago, so postings older than {cap} days weren't checked)"
    return max(min(MIN_WINDOW, cap), gap + 2), ""


def run(tr, interactive=True, priorities=None, area=None, deep=None, resume=False, catchup=None, company=None):
    """Scan the Watchlist. priorities = a set like {1} or {1, 2}; None = every active company.
    catchup = days: look back this far at every company read (Catch up on My Job Board), not just since the last scan;
    jobs you've been shown, skipped or saved aren't repeated. company = exact Watchlist name: only that company.
    resume = only the companies today's earlier runs couldn't read (the automatic scan's hourly retries).
    area = part of an area name (e.g. 'boston'): only matches there are listed.
    deep = part of a company name: scan just that company (even if paused) for every open matching job, any age."""
    scan = Scan(tr, area=area, deep=deep, catchup=catchup)
    scan.load()
    scan.read_companies(scan.choose(priorities, resume, company))
    scan.check_descriptions()
    scan.write_logs()
    scan.note_results()
    scan.save(whole_watchlist=not company)
    return scan.found


def _norm(x):
    return re.sub(r"[^a-z0-9]+", "", str(x or "").lower())


class Scan:
    def __init__(self, tr, area=None, deep=None, catchup=None):
        self.tr, self.s, self.geo_cfg = tr, tr.s, tr.geo_cfg
        self.area, self.deep, self.catchup = area, deep, catchup
        self.found = []       # New Matches rows this scan adds
        self.cands = []       # possible matches: their descriptions are read next
        self.companies = []   # one record per company read
        self.titles_log = []  # every posting read, and why it was or wasn't shown
        self.partial, self.gaps, self.filtered = [], [], []

    # -------------------------------------------------------------- 1. what's known before reading anything
    def load(self):
        import sheets
        s, tr = self.s, self.tr
        self.wl = sheets.read_watchlist(tr.wb)
        postings.register_eightfold_domains(self.wl)
        self.nm = sheets.read_new_matches(tr.wb)
        self.st = self._load_state()
        try:  # the record of how long postings stay open (the first time: filled from what's already saved)
            import review
            self.days_rec = posting_days.ensure_seeded(self.nm, review.read_decisions())
        except Exception:  # noqa: BLE001
            self.days_rec = posting_days.load()
        self.all_terms = [t.strip("\"“”'") for t in split_list(s.get("watch_terms"))]
        self.terms = self.all_terms[:SEARCH_TERMS_MAX]
        net.US_ONLY = "outside us" not in {a.strip().lower() for a in split_list(s.get("watch_areas"))}
        FETCH_NOTE.clear()
        self.on_list = {r.get("key") for r in self.nm if r.get("key")}
        self.tracked = {str(j.get("link") or "").split("?")[0].lower() for j in tr.jobs if j.get("link")}
        import common
        self.tracked |= {u.split("?")[0].lower() for u in (common.load_state().get("archived") or {})}  # archived: never again
        self.tracked_titles = [(_norm(j.get("company")), _norm(j.get("title")), self._place(j.get("location"), j.get("area")))
                               for j in tr.jobs if j.get("company") and j.get("title")]

    def _load_state(self):
        st = load_state()
        st.setdefault("seen", {})
        st.setdefault("first_run_done", {})
        st.setdefault("co", {})
        if st.get("v") != 2:
            # Earlier versions remembered every posting they looked at, so jobs hidden by your old settings could never
            # come back. Keep only the ones you were actually shown (they're on the New Matches tab).
            shown = {r.get("key") for r in self.nm if r.get("key")}
            st["seen"] = {k: v for k, v in st["seen"].items() if k in shown}
            st["v"] = 2
        return st

    def _place(self, loc, area=None):
        """Where a job is, for telling copies apart: its area ('Denver metro'), or the city when it's elsewhere.
        None when the place isn't known ('United States', '3 Locations')."""
        a = str(area or "")
        if not a and str(loc or "").strip():
            try:
                a = geo.classify(str(loc), self.geo_cfg).get("area") or ""
            except Exception:  # noqa: BLE001 - an unknown place is just unknown
                a = ""
        a = re.sub(r"\s*·\s*\d+\s*mi$", "", a).strip().lower()
        return a if a and not a.startswith("?") else None

    def already_tracked(self, company, title, loc=None):
        """Same title at the same company, in the same place, already in your tracker (e.g. added from LinkedIn or a
        referral link). The same title somewhere else is a different job: Lockheed's 'Mechanical Engineer - E2'
        in King of Prussia isn't the one in Littleton you have. An unknown place counts as the same."""
        c, t = _norm(company), _norm(title)
        same = [tp for tc, tt, tp in self.tracked_titles if t == tt and c and tc and (c in tc or tc in c)]
        if not same:
            return False
        here = self._place(loc)
        return here is None or any(tp is None or tp == here for tp in same)

    # -------------------------------------------------------------- 2. which companies
    def choose(self, priorities=None, resume=False, company=None) -> list:
        import sheets
        wl = self.wl
        if self.deep:
            active = [w for w in wl if w.get("url") and self.deep.lower() in str(w.get("company") or "").lower()]
            if not active:
                print(f"  No company on your Watchlist has '{self.deep}' in its name.")
            return active
        if company:
            active = [w for w in wl if w.get("url") and str(w.get("company") or "").strip().lower() == company.strip().lower()]
            if not active:
                print(f"  No company called '{company}' on your Watchlist.")
            return active
        active = [w for w in wl if is_active(w) and (priorities is None or sheets.priority_of(w) in priorities)]
        if not [w for w in wl if is_active(w)]:
            print("  Your Watchlist tab has no active companies yet. Add a company and its careers link there.")
        elif not active:
            print(f"  No active companies with priority {', '.join(map(str, sorted(priorities or [])))}.")
        if self.catchup:
            print(f"  Catch-up: postings from the last {self.catchup} days at {len(active)} compan{'ies' if len(active) != 1 else 'y'}"
                  f" (jobs you've already been shown, skipped or saved aren't repeated).")
        if resume:
            left = set(unfinished_today(self.tr, self.st))
            active = [w for w in active if (w.get("company") or w["url"]) in left]
            print(f"  Finishing today's scan: {len(active)} compan{'ies' if len(active) != 1 else 'y'} still to read.")
        return active

    # -------------------------------------------------------------- 3. read them, several at once
    def read_companies(self, active):
        """Several companies are read at once (each in its own thread, see PARALLEL); everything else (matching, your
        tracker, the state file) happens here, one company at a time, as each finishes. A company that fails for a
        moment (timeout, dropped connection) is tried once more after the others."""
        from concurrent.futures import ThreadPoolExecutor, as_completed
        CANCEL.clear()
        todo, first_round = list(active), True
        while todo:
            specs = [x for x in (self.prepare(w) for w in todo) if x]
            later = []
            ex = ThreadPoolExecutor(max_workers=max(1, PARALLEL))
            try:
                futs = {ex.submit(self.read, sp): sp for sp in specs}
                for f in as_completed(futs):
                    if self.finish(futs[f], f.result(), first_round):
                        later.append(futs[f]["w"])
            except KeyboardInterrupt:
                CANCEL.set()  # stop the other reads at their next request
                ex.shutdown(wait=True, cancel_futures=True)
                raise
            ex.shutdown(wait=True)
            todo, first_round = later, False
            if todo:
                print(f"\n  Trying {len(todo)} compan{'ies' if len(todo) != 1 else 'y'} again after a short pause...")
                time.sleep(RETRY_PAUSE)

    def prepare(self, w):
        """Which system, which window, which keywords: everything the read needs. None = can't be read."""
        s, deep, catchup = self.s, self.deep, self.catchup
        if not re.match(r"https?://", w["url"], re.I):
            w["url"] = "https://" + w["url"].lstrip("/")  # e.g. jobs.arup.com/... typed without https://
        name = w.get("company") or w["url"]
        sysname, params = self._system_of(w, name)
        if not sysname:
            return None
        w["system"] = sysname
        source = SOURCES[sysname]
        window, gap_note = window_for(w, s)
        company_key = f"{sysname}:{json.dumps(params, sort_keys=True)}"
        co_prev = self.st["co"].get(company_key) or {}
        kw_last = _iso(co_prev.get("kw_pass") or "")
        kw_due = not source.weekly_search or not isinstance(kw_last, dt.date) or \
            (today() - kw_last).days >= KEYWORD_PASS_DAYS
        walk_only = not kw_due and not deep and not catchup
        order_last = _iso(co_prev.get("order_checked") or "")
        full_read = source.checks_order and (bool(co_prev.get("unsorted")) or not isinstance(order_last, dt.date)
                                             or (today() - order_last).days >= ORDER_CHECK_DAYS)
        if kw_due and window is not None and source.weekly_search:
            window = max(window, int(num(s.get("watch_days"), 14)))  # the weekly keyword pass looks back the full window
        if gap_note.startswith(" (gap:"):
            self.gaps.append(name)
        if catchup and window is not None:
            window, gap_note = max(window, int(catchup)), f" (catch-up: postings from the last {max(window, int(catchup))} days)"
        if deep:
            window, gap_note = None, " (deep scan: every open matching job, any age)"
        extra, only = parse_keywords(w.get("keywords"))
        search = [t.strip("\"“”'") for t in extra] if (only and extra) else \
            (self.all_terms if source.all_terms else self.terms) + [t.strip("\"“”'") for t in extra]
        return {"w": w, "name": name, "sysname": sysname, "source": source, "params": params, "window": window,
                "gap_note": gap_note, "company_key": company_key, "walk_only": walk_only, "full_read": full_read,
                "extra": extra, "only": only, "search": search,
                "debug_tag": f"{sysname.lower()}-{re.sub(r'[^a-z0-9]+', '-', str(name).lower()).strip('-')}"}

    def _system_of(self, w, name):
        """The hiring system behind a careers link: from the link, an earlier run, or the page itself."""
        sysname, params = detect(w["url"])
        note = ""
        cached = None
        try:
            cached = json.loads(w.get("feed") or "null")
        except ValueError:
            pass
        if not sysname and cached and cached.get("url") == w["url"]:
            sysname, params = cached["system"], cached["params"]  # found on an earlier run
        if not sysname:
            print(f"  {name}: looking up which hiring system its careers page uses...")
            sysname, params, note = discover(w["url"])
            if sysname:
                w["feed"] = json.dumps({"url": w["url"], "system": sysname, "params": params})
        if not sysname:
            if not self.deep:
                _tried(self.st, name, done=True)  # nothing to retry today
            w["result"], w["system"] = f"Not supported: {note}. Open one of its jobs, click Apply, and try that page's link (see README > Supported job sites).", "?"
            print(f"  {name}: {w['result']}")
        return sysname, params

    def read(self, spec):
        """In a worker thread: read one company's postings (the slow part: the job site)."""
        with _sys_slot(spec["sysname"], spec["source"].at_once):
            CTX.window_days = spec["window"] if spec["window"] is not None else 3650
            CTX.walk_only, CTX.debug_tag, CTX.full_read = spec["walk_only"], spec["debug_tag"], spec["full_read"]
            CTX.d = {"note": {}, "board": {}, "walk": {}, "order": {}}  # a partial read belongs to this company only
            t0 = time.time()
            CTX.deadline = None if self.deep else t0 + COMPANY_MINUTES * 60 * (3 if self.catchup else 1)
            try:
                posts, err = FETCH[spec["sysname"]](spec["params"], spec["search"]), None
            except Exception as e:  # noqa: BLE001 - reported per company below
                posts, err = None, e
            finally:
                CTX.deadline = None
            return {"posts": posts, "err": err, "note": dict(CTX.d["note"]), "board": dict(CTX.d["board"]),
                    "order": dict(CTX.d["order"]), "t0": t0, "secs": time.time() - t0}

    # -------------------------------------------------------------- 4. what a read found -> possible matches
    def finish(self, spec, res, retry_ok) -> bool:
        """Back in the main thread, with one company's read. Returns True to try it again later."""
        if res["err"] is not None:
            return self._failed(spec, res["err"], retry_ok)
        w, name, sysname, source = spec["w"], spec["name"], spec["sysname"], spec["source"]
        window, gap_note, company_key = spec["window"], spec["gap_note"], spec["company_key"]
        posts, notes, st = res["posts"], res["note"], self.st
        if not self.deep:
            _tried(st, name, done=True)
        w["where"] = where_summary(posts, self.geo_cfg) or w.get("where")
        if self._small_first_scan(spec, res):
            window = None  # small company, first look: every matching job that's still open
            gap_note = " (first scan: small company, so every open matching job was checked, however old)"
        co = st["co"].setdefault(company_key, {"first": today().isoformat(), "last_match": None})
        if not spec["walk_only"] and source.weekly_search and notes.get(sysname) != OVERTIME_NOTE:
            co["kw_pass"] = today().isoformat()  # (cut short by the time limit: the weekly searches run again next scan)
        order = (res.get("order") or {}).get(sysname)
        if order:  # Workday: is this board one newest-first list? (unsorted ones are read to the end every scan)
            co["order_checked"], co["unsorted"] = today().isoformat(), order == "unsorted"
        if not posts and source.web_page:
            dbg = DEBUG_DIR / f"{spec['debug_tag']}.html"
            w["result"] = (f"0 postings read: the page may not be in the expected format. Report it (README > Contributing) with the file "
                           f"app/debug/{dbg.name}" if dbg.exists() else "0 postings read (no open jobs, or the page "
                           "format changed)")
            print(f"  {name} ({sysname}): {w['result']}")
            return False
        try:  # which postings are up, and which are gone (how long each company's stay open)
            posting_days.saw(self.days_rec, company_key, name, posts,
                             sysname in posting_days.WHOLE_BOARD and sysname not in notes, today())
        except Exception as e2:  # noqa: BLE001 - never let this stop a scan
            print(f"  (couldn't note how long {name}'s postings stay open: {type(e2).__name__})")
        comp = {"w": w, "co": co, "posts": len(posts), "kept": 0, "kinds": {},  # one shared record per company
                "note": (f" {notes[sysname]}" if sysname in notes else "") + gap_note}
        new = self.match(posts, name, source, company_key, w, comp, window, spec["extra"], spec["only"])
        self.companies.append(comp)
        if sysname in notes:
            self.partial.append(f"{name}: {notes[sysname].strip('()')}")
        st["first_run_done"][company_key] = today().isoformat()
        if notes.get(sysname) not in CUT_SHORT:  # cut short: Last checked stays, so the next window covers the rest
            w["checked"] = today()
        print(f"  {name} ({sysname}): {len(posts)} postings scanned, {new} possible match{'es' if new != 1 else ''}"
              f"{comp['note']}  [{res['secs']:.0f}s]")
        return False

    def _failed(self, spec, e, retry_ok) -> bool:
        """A company that couldn't be read: say why. Returns True to try it again later."""
        w, name, sysname = spec["w"], spec["name"], spec["sysname"]
        if CANCEL.is_set():
            return False
        if not self.deep:
            _tried(self.st, name)
        if spec["source"].web_page and getattr(getattr(e, "response", None), "status_code", 0) in (403, 429):
            w["result"] = f"{sysname} blocked the check for now (too many requests?); try again later"
            print(f"  {name} ({sysname}): {w['result']}")
            return False
        if isinstance(e, OverTime):
            w["result"] = (f"took over {COMPANY_MINUTES} min without finishing (a stuck site, or the Mac asleep); "
                           f"try again later")
        elif isinstance(e, Timeout):
            w["result"] = f"{sysname}'s site didn't answer in time; try again later"
        elif isinstance(e, NotJobData):
            w["result"] = (f"{sysname} sent a web page instead of job data (usually maintenance or a temporary "
                           f"block); try again in a few hours. If it keeps happening, report it with the file "
                           f"app/debug/{spec['debug_tag']}.html")
        else:
            w["result"] = f"Error reading the job feed ({type(e).__name__}); try again later"
        transient = isinstance(e, (Timeout, NetError, OverTime, requests.exceptions.ChunkedEncodingError,
                                   requests.exceptions.ReadTimeout))
        if transient and not self.deep and retry_ok:
            print(f"  {name} ({sysname}): {w['result'].split(';')[0]} - will try again at the end")
            return True
        print(f"  {name} ({sysname}): {w['result']}")
        return False

    def _small_first_scan(self, spec, res) -> bool:
        """A company's first scan, and it's small ("Watch: small company"): its older jobs count too.
        Size is only known when the site says so, or when it hands over its whole job list. Keyword-search sites
        (Workday, Eightfold, SuccessFactors...) only show search results, so an unknown size counts as big."""
        sysname, small = spec["sysname"], int(num(self.s.get("watch_small"), 60))
        first_scan = not isinstance(to_date(spec["w"].get("checked")), dt.date)
        board = res["board"].get(sysname) or (len(res["posts"]) if spec["source"].whole_list else small + 1)
        if sysname in res["note"]:
            board = small + 1  # a partial read can't show a company is small
        return bool(first_scan and small and board <= small and not self.deep)

    def match(self, posts, name, source, company_key, w, comp, window, extra=(), only=False) -> int:
        """Postings from any source (see scanner/source.py) -> possible matches. company_key + the posting's id is how
        a job is remembered; w = its Watchlist row ({} without one); comp = the company's record; window = days to
        look back (None = any age); extra, only = its own title keywords. Returns how many were added."""
        import sheets
        s, new = self.s, 0
        for pj in posts:
            key = f"{company_key}|{pj['id']}"
            log = [name, pj["title"], pj["location"], pj.get("posted"), "", pj["link"]]
            self.titles_log.append(log)
            log[4], label = self._judge(pj, key, name, source, w, window, extra, only, log)
            if log[4] != "possible match":
                continue
            kl = kw_lists(s)
            fit_title, _, _ = keyword_score(pj["title"], "", kl["normal"], kl["core"], kl["common"], kl["minus"])
            self.cands.append({"key": key, "comp": comp, "pj": pj, "kind": None, "log": log,
                               "row": {"found": today(), "company": name, "title": pj["title"],
                                       "track": track_of(pj["title"], s), "role_type": role_of(pj["title"], s),
                                       "co_priority": sheets.priority_of(w),
                                       "loc_tier": geo.classify(pj["location"], self.geo_cfg).get("tier") if pj["location"] else None,
                                       "location": pj["location"],
                                       "area": label, "posted": pj.get("posted"), "quick": round(fit_title or 0, 1),
                                       "link": pj["link"], "action": None, "source": source.name, "key": key}})
            new += 1
        return new

    def _judge(self, pj, key, name, source, w, window, extra, only, log):
        """(why this posting is or isn't shown, its area). Only jobs you're shown are remembered: the rest are checked
        again next time, so changing your settings or Max Tier brings them back."""
        s, geo_cfg = self.s, self.geo_cfg
        if key in self.st["seen"] or key in self.on_list:
            return "already shown before", None
        if pj["link"] and pj["link"].split("?")[0].lower() in self.tracked:
            return "already in your tracker", None
        if self.already_tracked(name, pj["title"], pj.get("location")):
            return "already in your tracker (same title)", None
        if window is not None and pj.get("posted") and (today() - pj["posted"]).days > window:
            return f"older than this scan's {window} days", None  # not "new"
        if source.locate and (re.fullmatch(r"\d+ locations?", pj["location"].strip(), re.I)
                              or unclear_place(pj["location"])) and title_ok(pj["title"], s, extra, only)[0]:
            pj["location"] = source.locate(pj)  # "3 Locations" / "Caesarea" -> the actual places + country
            log[2] = pj["location"]
        ok, why, label, _ = matches(pj, s, extra, geo_cfg, only)
        if not ok:
            return (f"location: {label or '?'}" if why == "location" else why), label
        mt = _max_tier(w)
        if mt and pj["location"]:
            tier = geo.classify(pj["location"], geo_cfg).get("tier")
            if tier and tier > mt:
                return f"outside Max Tier {mt} (tier {tier}: {label})", label
        if self.area and not any(area_hit(a, str(label or "").split(" · ")[0]) for a in split_list(self.area)):
            return f"outside the areas picked this time ({label})", label
        return "possible match", label

    # -------------------------------------------------------------- 5. their descriptions
    def check_descriptions(self):
        """Pass 2: read the descriptions of the possible matches only, then check experience / degree / required skills."""
        cands, st, filtered = self.cands, self.st, self.filtered
        show_filtered = str(self.s.get("watch_show_filtered") or "Yes").strip().lower().startswith("y")
        if not cands:
            return
        t1 = time.time()
        print(f"\n  Checking {len(cands)} job description{'s' if len(cands) != 1 else ''}...", end="", flush=True)
        postings.check_requirements(cands, self.s)
        for c in cands:
            comp, row = c["comp"], c["row"]
            c["log"][4] = (f"filtered: {row['filtered']}" if row.get("filtered") else
                           "MATCH" + (" (posting not read)" if str(row.get("requirements", "")).startswith("not checked") else ""))
            if row.get("filtered"):
                filtered.append(c)
                comp["kinds"][c["kind"]] = comp["kinds"].get(c["kind"], 0) + 1
                if show_filtered:
                    st["seen"][c["key"]] = today().isoformat()  # shown greyed once, not again tomorrow
                    self.found.append(row)
            else:
                comp["kept"] += 1
                st["seen"][c["key"]] = today().isoformat()
                self.found.append(row)
        kinds = {}
        for c in filtered:
            kinds[c["kind"]] = kinds.get(c["kind"], 0) + 1
        print(f" done ({time.time() - t1:.0f}s): {len(cands) - len(filtered)} match"
              f"{'es' if len(cands) - len(filtered) != 1 else ''}"
              + (f", {len(filtered)} filtered (" + ", ".join(f"{k} {n}" for k, n in kinds.items()) + ")"
                 + (" - greyed on New Matches" if show_filtered else " - see app/debug/skipped.csv") if filtered else ""))

    # -------------------------------------------------------------- 6. the logs, the Watchlist's results, saving
    def write_logs(self):
        write_skipped(self.filtered)
        write_titles(self.titles_log)
        if self.partial:
            print("\n  Partly checked (run these again later to catch the rest):")
            for line in self.partial:
                print(f"    - {line}")

    def note_results(self):
        """Each company's Last result on the Watchlist."""
        quiet_days = int(num(self.s.get("watch_quiet"), 30))
        for comp in self.companies:
            w, co = comp["w"], comp["co"]
            if comp["kept"]:
                co["last_match"] = today().isoformat()
            w["result"] = (f"{comp['posts']} postings scanned, {comp['kept']} new match{'es' if comp['kept'] != 1 else ''}"
                           + (" · filtered: " + ", ".join(f"{k} {n}" for k, n in comp["kinds"].items()) if comp["kinds"] else "")
                           + comp["note"])
            first, last = _iso(co.get("first") or ""), _iso(co.get("last_match") or "")
            if quiet_days and isinstance(first, dt.date) and (today() - first).days >= quiet_days and \
                    not (isinstance(last, dt.date) and (today() - last).days < quiet_days):
                w["result"] += f" · quiet: no new matches in {quiet_days}+ days (consider Active = No)"

    def _clear_undecided(self):
        """Jobs left undecided too long go to Skipped (reason 'No decision after N days') instead of piling up."""
        try:
            import review
            n_clear = review.auto_clear(self.nm, self.s, self.tr.apply_rules(), also=self.found)
        except Exception as e:  # never let this stop a scan
            n_clear = 0
            print(f"\n  ! Couldn't move undecided jobs to Skipped ({type(e).__name__}: {e}).")
        try:  # keep the posting text of every job you've decided on, before the 30-day cache forgets it
            import review
            review.backfill_texts(self.tr.jobs)
        except Exception:
            pass
        if n_clear:
            print(f"\n  Moved {n_clear} job{'s' if n_clear != 1 else ''} you hadn't decided on to Skipped on My Job Board "
                  f"(reason 'No decision after N days'). Bring back there puts one back.")

    def save(self, whole_watchlist=True):
        """New Matches, the Watchlist and what the next scan needs to know (the workbook itself is saved by the caller)."""
        import sheets
        tr, st, found = self.tr, self.st, self.found
        # real matches first (newest, then quick score); filtered ones below them
        found.sort(key=lambda r: (bool(r.get("filtered")), -(r["posted"] or dt.date(2000, 1, 1)).toordinal(), -r["quick"]))
        self._clear_undecided()
        keep_days = 30  # review.KEEP_DAYS: undecided jobs found longer ago leave New Matches (logged to Skipped above)
        old = [r for r in self.nm if r.get("found") and (today() - to_date(r["found"])).days <= keep_days
               and str(r.get("action") or "").lower() not in ("dismiss", "dismissed")]
        rows, n_copies = new_matches.merge_copies(found + old)
        rows.sort(key=new_matches.nm_order)
        if n_copies:
            print(f"\n  {n_copies} identical cop{'ies' if n_copies != 1 else 'y'} of jobs already listed folded into one row "
                  f"(see 'Same Job, Other Links').")
        sheets.write_watchlist(tr.wb, self.wl)
        new_matches.fill_columns(tr, rows)
        sheets.write_new_matches(tr.wb, rows, n_new=sum(1 for r in found if not r.get("filtered")))
        if self.catchup and whole_watchlist:
            st.pop("gap", None)  # caught up: the board's "long break" note goes away
        elif self.gaps and not self.deep and not self.catchup:  # a scan after a long break: older postings weren't checked
            st["gap"] = {"date": today().isoformat(), "companies": len(self.gaps), "days": int(num(self.s.get("watch_days"), 14))}
        save_state(st)
        try:
            posting_days.save(self.days_rec)
        except Exception as e:  # noqa: BLE001
            print(f"  (couldn't save how long postings stay open: {type(e).__name__})")
