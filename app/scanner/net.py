"""Web requests for the scan: how sites are asked, how long one company may take, and the shared page-by-page reads.

CTX holds what the company being read needs to know, per thread. FETCH_NOTE, BOARD_SIZE, WALK_INFO and ORDER are what
a reader reports back about that company besides its postings."""
from __future__ import annotations

import threading
import time
from collections.abc import MutableMapping

import requests
from requests import ConnectionError as NetError, HTTPError, Timeout

from common import APP_DIR, today

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/129.0 Safari/537.36")
H = {"User-Agent": UA, "Accept": "application/json, text/html;q=0.9, */*;q=0.8", "Accept-Language": "en-US,en;q=0.9"}


class _Ctx(threading.local):
    """What the company being read needs to know (its window, time limit...). Each company is read in its own
    thread (several at once), so this is kept per thread."""
    def __init__(self):
        self.window_days, self.walk_only, self.debug_tag, self.deadline, self.sess = 14, False, None, None, None
        self.full_read = False  # Workday: read the whole board, not just back to the window (see fetch_workday)
        self.d = {"note": {}, "board": {}, "walk": {}, "order": {}}


CTX = _Ctx()


class _ThreadDict(MutableMapping):
    """A dict per thread: FETCH_NOTE / BOARD_SIZE / WALK_INFO belong to the company read in this thread."""
    def __init__(self, k):
        self.k = k

    def _m(self):
        return CTX.d[self.k]

    def __getitem__(self, key):
        return self._m()[key]

    def __setitem__(self, key, v):
        self._m()[key] = v

    def __delitem__(self, key):
        del self._m()[key]

    def __iter__(self):
        return iter(self._m())

    def __len__(self):
        return len(self._m())


def get(url, **kw):
    return requests.get(url, headers=H, timeout=25, **kw)


def hget(url, **kw):
    """A careers web page (HTML), asked for the way a browser asks."""
    return requests.get(url, headers={**H, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"},
                        timeout=30, **kw)


US_ONLY = True  # set from Settings each run: False when you include "Outside US"


class NotJobData(Exception):
    """The site answered with a web page (maintenance, sign-in or a block) instead of job data."""


DEBUG_DIR = APP_DIR / "debug"
FETCH_NOTE = _ThreadDict("note")  # system -> note about a partial read (this company's)
WALK_INFO = _ThreadDict("walk")    # system -> pages of the no-keyword newest-first list read (Apple, Google)
# CTX.walk_only: True = skip the keyword searches when the newest-first read reached the end of the window
BOARD_SIZE = _ThreadDict("board")  # system -> total postings on the company's board, when the site says
ORDER = _ThreadDict("order")       # system -> "sorted" / "unsorted": was the board one newest-first list (Workday)
_SYS_SEM, _SYS_LOCK = {}, threading.Lock()
CANCEL = threading.Event()  # Ctrl+C: the other reads stop at their next request


def _sys_slot(sysname, at_once):
    """A turn to read a company on this hiring system: at most at_once at the same time (Source.at_once)."""
    with _SYS_LOCK:
        if sysname not in _SYS_SEM:
            _SYS_SEM[sysname] = threading.Semaphore(at_once)
        return _SYS_SEM[sysname]


COMPANY_MINUTES = 10  # one company may take this long (healthy big boards: up to ~5.5 min on the weekly pass)
# CTX.deadline: time.time() by which the company being read must finish (None = no limit: deep scans)
OVERTIME_NOTE = f"(stopped after {COMPANY_MINUTES} min: kept what was read; the rest is read next scan)"
SLOWDOWN_NOTE = "(Eightfold asked to slow down partway: kept what was read; the rest is read next scan)"
CUT_SHORT = (OVERTIME_NOTE, SLOWDOWN_NOTE)  # Last checked stays, so the next scan's window covers the rest


class OverTime(Exception):
    """A company ran past its time limit inside a single request (a hung site, or the Mac asleep)."""


_session_request = requests.Session.request


def _guarded_request(self, *a, **k):
    # the hard limit: once a company is past its time (plus a little for the page loops to stop by themselves),
    # no further request is made for it; requests.get/post go through here too
    if CANCEL.is_set() or (CTX.deadline is not None and time.time() > CTX.deadline + 30):
        raise OverTime()
    return _session_request(self, *a, **k)


requests.Session.request = _guarded_request


def over_time(sysname) -> bool:
    """True once the company being read has used up its time (a stuck or very slow site): the caller keeps what it
    has read and stops. Last checked then stays put, so the next scan looks back far enough to cover the rest."""
    if CTX.deadline is None or time.time() < CTX.deadline:
        return False
    FETCH_NOTE[sysname] = OVERTIME_NOTE
    return True


def _save_debug(name, html):
    try:
        DEBUG_DIR.mkdir(exist_ok=True)
        (DEBUG_DIR / f"{CTX.debug_tag or name}.html").write_text(html)
    except Exception:
        pass


def site_get(url, params):
    """Apple/Google search page: a browser-style session, a generous wait and one retry."""
    if CTX.sess is None:  # one per thread: companies read at the same time don't share cookies
        CTX.sess = requests.Session()
        CTX.sess.headers.update({**H, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"})
    last = None
    for attempt in range(2):
        try:
            r = CTX.sess.get(url, params=params, timeout=(10, 45))
            if r.status_code in (429, 503) and attempt == 0:
                time.sleep(8)
                continue
            r.raise_for_status()
            return r
        except (Timeout, NetError) as e:
            last = e
            time.sleep(5)
    raise last or Timeout()


# Both sites put the search results inside the page itself. We read that data; if the layout ever changes,
# the page is saved to app/debug/ so it can be sent to Claude for a fix.
SITE_PAGES = 3        # x ~20 results per search term
SITE_WALK_PAGES = 40  # x ~20: the no-keyword, newest-first read back to your scan window (Apple, Google)


def _search_site(sysname, url, qkey, base_params, parser, terms, short=15):
    """First read the whole list newest-first (no keyword) back to your scan window, so every recent job is seen;
    then search each keyword the same way (catches anything the no-keyword list leaves out).
    A keyword that times out is skipped; if two in a row fail, stop and keep what was read.
    short: a page with fewer jobs than this is the last one. 0 = never judge by size (Apple: every page has 20 rows,
    but a job listed for several teams is one job, so a full page often reads as 8-18 jobs; Dec 2026)."""
    out, failed, streak, complete = {}, [], 0, False
    WALK_INFO[sysname] = 0
    try:
        for page in range(1, SITE_WALK_PAGES + 1):
            r = site_get(url, {**base_params, qkey: "", "page": page})
            posts = parser(r.text)
            WALK_INFO[sysname] = page
            new = [j for j in posts if j["id"] not in out]
            out.update({j["id"]: j for j in new})
            dated = [j["posted"] for j in posts if j.get("posted")]
            if len(posts) < short or not new or (dated and all((today() - d).days > CTX.window_days for d in dated)):
                complete = True
                break
            time.sleep(0.6)
    except HTTPError:
        raise
    except Exception:
        failed.append("(newest-first list)")
    for term in ([] if (CTX.walk_only and complete) else [t for t in (terms or []) if t]):
        try:
            for page in range(1, SITE_PAGES + 1):
                r = site_get(url, {**base_params, qkey: term, "page": page})
                posts = parser(r.text)
                if not posts and page == 1 and not out:
                    _save_debug(sysname.lower(), r.text)
                new = [j for j in posts if j["id"] not in out]
                out.update({j["id"]: j for j in new})
                dated = [j["posted"] for j in posts if j.get("posted")]
                if len(posts) < short or not new or (dated and (today() - min(dated)).days > CTX.window_days):
                    break
                time.sleep(0.6)
            streak = 0
        except HTTPError:
            raise
        except Exception:
            failed.append(term or "(all)")
            streak += 1
            if streak >= 2:
                break
        time.sleep(0.6)
    if failed and not out:
        raise Timeout(f"{sysname} didn't answer")
    kw = [f for f in failed if f != "(newest-first list)"]
    if kw:
        FETCH_NOTE[sysname] = f"(slow site: skipped {len(kw)} keyword search{'es' if len(kw) > 1 else ''})"
    elif failed:
        FETCH_NOTE[sysname] = "(couldn't read the full newest-first list; used keyword searches only)"
    return list(out.values())


def _paged(sysname, terms, fetch_page, per_page, max_pages=4):
    """Shared paging loop for keyword-search sites (newest first where the site allows)."""
    out = {}
    for n, term in enumerate([""] + [t for t in terms if t]):
        for page in range(max_pages if term else 1):
            html, posts = fetch_page(term, page)
            if n == 0 and page == 0 and not posts:
                _save_debug(sysname.lower(), html)
                return []
            new = [j for j in posts if j["id"] not in out]
            out.update({j["id"]: j for j in new})
            dated = [j["posted"] for j in posts if j.get("posted")]
            if len(posts) < per_page * 0.8 or not new or (dated and (today() - min(dated)).days > CTX.window_days):
                break
            time.sleep(0.3)
    return list(out.values())
