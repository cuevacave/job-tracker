"""Pass 2: read the descriptions of possible matches; deadlines, pay and the requirement checks."""
from __future__ import annotations

import time
from urllib.parse import urlparse

from common import num, today
from scanner.filters import local_only
from scanner.records import _load_desc_cache, _save_desc_cache
from scoring import keyword_score, kw_lists

SLOW_HOSTS = ("eightfold", "careers.qualcomm", "careers.appliedmaterials", "jobs.northropgrumman")


def register_eightfold_domains(wl):
    """Tell the description reader which Eightfold 'domain' each branded careers host uses (from the Watchlist
    link's ?domain=...), e.g. jobs.northropgrumman.com -> ngc.com. Without it Northrop descriptions can't be read."""
    import extract
    from urllib.parse import parse_qs
    for w in wl or []:
        for url in (w.get("url"),):
            try:
                u = urlparse(str(url or ""))
                d = (parse_qs(u.query).get("domain") or [None])[0]
                if u.netloc and d:
                    extract.EIGHTFOLD_DOMAINS[u.netloc.lower()] = d
            except (ValueError, AttributeError, TypeError):
                pass


SITE_DEADLINES = {}  # link -> the closing date the job site itself lists (ISO), from the last fetch or the cache


def _cache_entry(link, text) -> dict:
    e = {"d": today().isoformat(), "t": text[:20000]}
    if SITE_DEADLINES.get(link):
        e["dl"] = SITE_DEADLINES[link]
    return e


def deadline_of(link, desc, posted=None, found=None):
    """A job's last day to apply: the date its site lists, else the one its posting states. None when there's none,
    or when it's before the job was posted (a date from some other sentence)."""
    import perks
    from apply import _date
    start = _date(posted) or _date(found)
    d = _date(SITE_DEADLINES.get(link)) or _date(perks.find_deadline(desc or "", _date(posted)))
    if d and start and d < start:
        return None
    return d


def fetch_descriptions(cands: list) -> dict:
    """{link: description text or None}. Several companies at once; one site at a time per company (slow sites
    spaced out); 30-day cache so a filtered job isn't downloaded again tomorrow."""
    from concurrent.futures import ThreadPoolExecutor
    import extract
    cache = _load_desc_cache()
    out, todo = {}, {}
    for c in cands:
        link = c["pj"]["link"]
        if c["pj"].get("text"):
            out[link] = c["pj"]["text"]
        elif link in cache:
            out[link] = cache[link].get("t")
            if cache[link].get("dl"):
                SITE_DEADLINES[link] = cache[link]["dl"]
        elif link:
            todo.setdefault(urlparse(link).netloc.lower(), []).append(link)

    def work(host_links):
        host, links = host_links
        delay = 1.2 if any(h in host for h in SLOW_HOSTS) else 0.3
        res = {}
        for i, link in enumerate(links):
            try:
                d = extract.extract(link, None)
                text = d.get("description") or ""
                res[link] = text if len(text) >= 200 else None
                if d.get("deadline"):  # the closing date the job site lists on its own (Workday, Greenhouse...)
                    SITE_DEADLINES[link] = str(d["deadline"])[:10]
            except Exception:
                res[link] = None
            if i < len(links) - 1:
                time.sleep(delay)
        return res

    if todo:
        with ThreadPoolExecutor(max_workers=6) as ex:
            for res in ex.map(work, todo.items()):
                for link, text in res.items():
                    out[link] = text
                    if text:
                        cache[link] = _cache_entry(link, text)
        # one more try for the ones that failed: usually a busy site saying "slow down" for a moment
        retry = {}
        for host, links in todo.items():
            miss = [l for l in links if not out.get(l)]
            if miss:
                retry[host] = miss
        if retry:
            time.sleep(5)
            with ThreadPoolExecutor(max_workers=6) as ex:
                for res in ex.map(work, retry.items()):
                    for link, text in res.items():
                        if text:
                            out[link] = text
                            cache[link] = _cache_entry(link, text)
        _save_desc_cache(cache)
    return out


def check_requirements(cands: list, s) -> None:
    """Fills each candidate's row with Pay, Requirements and (if it fails a check) Filtered."""
    import reqcheck
    from common import fmt_pay, parse_pay
    descs = fetch_descriptions(cands)
    kl = kw_lists(s)
    for c in cands:
        row, desc = c["row"], descs.get(c["pj"]["link"])
        if not desc:
            row["requirements"], row["filtered"], c["kind"] = "not checked (couldn't read the posting)", None, None
            continue
        r = reqcheck.check(desc, s)
        row["requirements"], row["filtered"], c["kind"], c["evidence"] = r["requirements"], r["filtered"], r["kind"], r["evidence"]
        row["deadline"] = deadline_of(c["pj"]["link"], desc, row.get("posted"), row.get("found"))
        local = local_only(desc, s)
        if local and not row["filtered"] and not str(row.get("area") or "").startswith("Home"):
            row["filtered"], c["kind"], c["evidence"] = f"local candidates only “{local[:90]}”", "local", local
        lo, hi, unit = parse_pay(desc)
        if lo:
            row["pay"] = fmt_pay(lo, hi, unit)
            top = num(hi or lo) * (2080 if str(unit).startswith("H") else 1)
            floor = num(s.get("min_pay"))
            if not row["filtered"] and floor and top < floor and \
                    str(s.get("watch_pay_filter") or "Yes").strip().lower().startswith("y"):
                yearly = f" (about ${top:,.0f}/yr at most)" if str(unit).startswith("H") else ""
                row["filtered"], c["kind"] = f"pay: {row['pay']}{yearly}, below your minimum ${floor:,.0f}", "pay"
            start = num(lo) * (2080 if str(unit).startswith("H") else 1)
            ceiling = num(s.get("watch_pay_ceiling"))
            if not row["filtered"] and ceiling and start >= ceiling:
                row["filtered"], c["kind"] = (f"pay: starts at ${start:,.0f}, at or above your senior-level line "
                                              f"${ceiling:,.0f}"), "pay"
        q, _, _ = keyword_score(c["pj"]["title"], desc, kl["normal"], kl["core"], kl["common"], kl["minus"])
        if q is not None:
            row["quick"] = round(q, 1)


def short_window_rows(rows: list, s) -> list:
    """New matches that passed your filters and close soon after posting ("Watch: short window (days)"), soonest
    deadline first."""
    from apply import ApplyRules, _date
    rules = ApplyRules(s, [])
    out = [r for r in rows if not r.get("filtered") and rules.is_short(r.get("posted") or r.get("found"), r.get("deadline"))]
    return sorted(out, key=lambda r: _date(r.get("deadline")))


def short_window_note(rows: list, s) -> str:
    """'Short window: Medtronic - Program Manager, closes Dec 18 (+1 more)', or '' when the scan found none."""
    from apply import _date
    short = short_window_rows(rows, s)
    if not short:
        return ""
    r = short[0]
    more = f" (+{len(short) - 1} more)" if len(short) > 1 else ""
    return (f"Short window: {r.get('company')} - {str(r.get('title') or '')[:60]}, closes "
            f"{_date(r.get('deadline')):%b %d}{more}. See New Matches.")
