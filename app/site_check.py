"""Site Check (reads only; changes nothing in your tracker).

For companies the scanner can't read, saves exactly what their careers site sends back, so the reader can be fixed:
  app/debug/sitecheck/<company>-*.txt / .html  and a summary in app/debug/sitecheck/summary.txt
Usage: Site Check.command             -> Bayer, Northrop Grumman, Motional, Lockheed Martin, plus Apple/Google list check
       python site_check.py "<link>"   -> just that careers link
"""
from __future__ import annotations

import json
import re
import sys
import time
from urllib.parse import urlparse

import requests

import sheets
import watcher
from common import Tracker

OUT = watcher.DEBUG_DIR / "sitecheck"
DEFAULT = ["bayer", "northrop", "motional", "lockheed"]
# after fixing a Watchlist link, run again to confirm the app reads it
EXTRA_LINKS = {"lockheed": "https://lockheedmartin.eightfold.ai/careers"}


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")[:40]


def save(name, text):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(text if isinstance(text, str) else str(text), encoding="utf-8")


def grab(tag, url, lines, **kw):
    """GET a URL, save status/headers/body; return the response (or None)."""
    try:
        r = requests.get(url, headers=watcher.H, timeout=25, allow_redirects=True, **kw)
    except Exception as e:
        lines.append(f"    {tag}: FAILED {type(e).__name__}: {str(e)[:150]}")
        return None
    body = r.text or ""
    lines.append(f"    {tag}: HTTP {r.status_code}, {len(body):,} chars, final URL {r.url[:150]}")
    save(f"{tag}.txt", f"URL: {url}\nFINAL: {r.url}\nSTATUS: {r.status_code}\nHEADERS: {dict(r.headers)}\n\n{body[:400000]}")
    return r


def check_company(name, url, lines):
    tag = slug(name)
    lines.append(f"{name}: {url}")
    try:
        sysname, params = watcher.detect(url)
    except Exception as e:
        sysname, params = None, None
        lines.append(f"    detect: error {type(e).__name__}")
    if not sysname:
        try:
            sysname, params, note = watcher.discover(url)
            lines.append(f"    discover: {sysname} {json.dumps(params)[:200] if params else ''} {note}")
        except Exception as e:
            lines.append(f"    discover: error {type(e).__name__}")
    else:
        lines.append(f"    detect: {sysname} {json.dumps(params)[:200] if params else ''}")
    if sysname == "Eightfold" and params:
        lines.append(f"    domain named on the careers page: {watcher._eightfold_page_domain(params)}")
    r = grab(f"{tag}-page", url, lines)
    if r is not None:
        try:
            found = watcher.page_system(r.url, r.text)
            lines.append(f"    page says: {found}")
        except Exception as e:
            lines.append(f"    page check: error {type(e).__name__}")
        hints = sorted(set(re.findall(r"(myworkdayjobs\.com/[\w/-]+|eightfold\.ai|icims\.com|successfactors|"
                                      r"phenompeople|oraclecloud\.com|greenhouse\.io|lever\.co|ashbyhq|smartrecruiters|"
                                      r"brassring|taleo|avature|radancy|talentbrew|jobvite|workable|dayforce|ukg)", r.text, re.I)))
        lines.append(f"    systems mentioned in page: {', '.join(hints[:12]) or 'none'}")
    if sysname == "Eightfold" and params:
        host = params.get("host") or urlparse(url).netloc
        dom = params.get("domain") or ""
        grab(f"{tag}-eightfold-v2", f"https://{host}/api/apply/v2/jobs?domain={dom}&start=0&num=10&query=engineer", lines)
        time.sleep(2)
        grab(f"{tag}-eightfold-pcsx",
             f"https://{host}/api/pcsx/search?domain={dom}&query=engineer&location=United%20States&start=0", lines)
    try:
        t0 = time.time()
        watcher.FETCH_NOTE.clear()
        jobs = watcher.FETCH[sysname](params, ["engineer"]) if sysname in watcher.FETCH and params else None
        if jobs is not None:
            lines.append(f"    app reader: {len(jobs)} postings in {time.time() - t0:.0f}s "
                         f"{watcher.FETCH_NOTE.get(sysname, '')}")
            save(f"{tag}-reader.json", json.dumps(jobs[:30], default=str, indent=1))
    except Exception as e:
        lines.append(f"    app reader: ERROR {type(e).__name__}: {str(e)[:200]}")
    lines.append("")


def check_lists(lines):
    """Apple / Google: does the no-keyword newest-first list work, and is it in date order?"""
    for sysname, url, qkey, base, parser in [
            ("Apple", "https://jobs.apple.com/en-us/search", "search",
             {"sort": "newest", "location": "united-states-USA"}, watcher.parse_apple),
            ("Google", "https://www.google.com/about/careers/applications/jobs/results/", "q",
             {"location": "United States", "sort_by": "date"}, watcher.parse_google)]:
        dates, n = [], 0
        try:
            for page in (1, 2, 3):
                r = watcher.site_get(url, {**base, qkey: "", "page": page})
                posts = parser(r.text)
                n += len(posts)
                dates += [j.get("posted") for j in posts]
                if page == 1:
                    save(f"{sysname.lower()}-list-page1.html", r.text)
                time.sleep(0.8)
            known = [d for d in dates if d]
            breaks = sum(1 for a, b in zip(known, known[1:]) if b > a)
            lines.append(f"{sysname} no-keyword list: {n} postings on 3 pages, {len(known)} with dates, "
                         f"{breaks} out of date order, newest {max(known) if known else '?'}, "
                         f"oldest {min(known) if known else '?'}")
        except Exception as e:
            lines.append(f"{sysname} no-keyword list: ERROR {type(e).__name__}: {str(e)[:150]}")


CANDIDATES = {}
B = "https://bostonscientific.eightfold.ai/api/pcsx/search?domain=bostonscientific.com&query=&location=United%20States"
Q = "https://careers.qualcomm.com/api/pcsx/search?domain=qualcomm.com&query=&location=United%20States"
RAW = {}
RAW_OLD = {  # earlier probes (Nov 24), kept for reference
    "ef-bsci-default": B + "&start=0",
    "ef-bsci-sort-timestamp": B + "&start=0&sort_by=timestamp",
    "ef-bsci-sort-date": B + "&start=0&sort_by=date",
    "ef-bsci-sort-page2": B + "&start=10&sort_by=timestamp",
    "ef-qcom-sort-timestamp": Q + "&start=0&sort_by=timestamp",
    "ef-qcom-default": Q + "&start=0",
    "amazon-api": "https://www.amazon.jobs/en/search.json?base_query=engineer&loc_query=United%20States&country=USA"
                  "&sort=recent&result_limit=20&offset=0",
    "jazzhr-aerotech": "https://aerotech.applytojob.com/apply",
    "applicantstack-nissha": "https://nissha.applicantstack.com/x/openings",
    "l3harris-search": "https://careers.l3harris.com/en/search-jobs",
    "l3harris-ajax": "https://careers.l3harris.com/en/search-jobs/results?ActiveFacetID=0&CurrentPage=1"
                     "&RecordsPerPage=15&Keywords=engineer&SearchResultsModuleName=Search+Results&SearchType=1",
    "curtisswright-careers": "https://curtisswright.com/careers",
    "hitachi-careers": "https://careers.hitachi.com/",
    "hitachirail-careers": "https://www.hitachirail.com/careers/",
    "daedalus": "https://daed.com/employment",
}


def quick(name, url, lines):
    """Does the app recognize this link and read jobs from it? (one keyword, no raw dumps)"""
    t0 = time.time()
    try:
        sysname, params = watcher.detect(url)
        how = "link"
        if not sysname:
            sysname, params, note = watcher.discover(url)
            how = "page"
        if not sysname:
            lines.append(f"  NOT RECOGNIZED  {name[:30]:30} {note[:90]}  ({url[:80]})")
            return
        watcher.FETCH_NOTE.clear()
        watcher.WINDOW_DAYS = 3650
        jobs = watcher.FETCH[sysname](params, ["engineer"])
        us = sum(1 for j in jobs if not watcher.geo.is_foreign("", j.get("location", "")))
        status = "OK" if jobs else "0 JOBS"
        lines.append(f"  {status:15} {name[:30]:30} {sysname} (from {how}): {len(jobs)} postings, ~{us} US  "
                     f"[{time.time() - t0:.0f}s] {watcher.FETCH_NOTE.get(sysname, '')}")
        save(f"{slug(name)}-reader.json", json.dumps(jobs[:15], default=str, indent=1))
    except Exception as e:
        lines.append(f"  ERROR           {name[:30]:30} {type(e).__name__}: {str(e)[:120]}  ({url[:80]})")


def main():
    lines = []
    args = sys.argv[1:]
    if not args:  # default: every Watchlist company never scanned yet, plus link candidates
        tr = Tracker()
        # only the companies listed in app/debug/sitecheck/next.txt (one name per line); none listed = none
        nxt = OUT / "next.txt"
        names = [x.strip().lower() for x in nxt.read_text().splitlines() if x.strip()] if nxt.exists() else []
        rows = [w for w in sheets.read_watchlist(tr.wb)
                if w.get("url") and any(n in str(w.get("company") or "").lower() for n in names)]

        print(f"  Checking {len(rows) + len(CANDIDATES)} links (about 10-20 seconds each)...\n")
        for w in rows:
            quick(str(w.get("company")), w["url"], lines)
            print(lines[-1])
        for name, url in CANDIDATES.items():
            quick(name, url, lines)
            print(lines[-1])
        for tag, url in RAW.items():
            r = grab(tag, url, lines)
            print(lines[-1])
            try:  # posted dates in the order the feed returned them
                pos = ((r.json() or {}).get("data") or {}).get("positions") or []
                ts = [p.get("postedTs") or p.get("t_create") for p in pos]
                import datetime as _dt
                days = [_dt.datetime.utcfromtimestamp(int(x)).strftime("%m-%d") if x else "?" for x in ts]
                lines.append(f"      count={((r.json() or {}).get('data') or {}).get('count')} order: {' '.join(days)}")
                print(lines[-1])
            except Exception as e:
                lines.append(f"      (not readable: {type(e).__name__})")
            time.sleep(2)
        save("untested.txt", "\n".join(lines) + "\n")
        print("\n  Saved to app/debug/sitecheck/untested.txt. Nothing in your tracker was changed.")
        return
    if args and args[0].startswith("http"):
        check_company(urlparse(args[0]).netloc, args[0], lines)
    else:
        want = [a.lower() for a in args] or DEFAULT
        tr = Tracker()
        seen = set()
        for w in sheets.read_watchlist(tr.wb):
            name = str(w.get("company") or "")
            if w.get("url") and any(k in name.lower() for k in want):
                seen.update(k for k in want if k in name.lower())
                check_company(name, w["url"], lines)
        for k in want:
            if k not in seen and k in EXTRA_LINKS:
                check_company(k.title(), EXTRA_LINKS[k], lines)
        if not args:
            check_lists(lines)
    save("summary.txt", "\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"\n  Saved to app/debug/sitecheck/. Nothing in your tracker was changed.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n  Stopped.")
