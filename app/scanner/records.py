"""What the scan keeps between runs (watch_state.json, desc_cache.json) and the lists it writes to app/debug."""
from __future__ import annotations

import datetime as dt
import json
import re
import time
from urllib.parse import urlparse

import requests

import safe_save
from common import APP_DIR, to_date, today
from scanner.filters import is_active
from scanner.net import DEBUG_DIR

STATE_PATH = APP_DIR / "watch_state.json"


def load_state():
    try:
        return json.loads(STATE_PATH.read_text())
    except Exception:
        return {"seen": {}, "first_run_done": {}}


def save_state(st):
    cutoff = (today() - dt.timedelta(days=240)).isoformat()
    st["seen"] = {k: v for k, v in st["seen"].items() if v >= cutoff}
    safe_save.write_text(STATE_PATH, json.dumps(st, indent=1))


MAX_TRIES = 3  # a company that can't be read is tried in up to this many runs a day (the automatic scan's hourly retries)


def _tries(st, name) -> dict:
    t = (st.setdefault("tries", {}).get(name) or {})
    return t if t.get("d") == today().isoformat() else {"d": today().isoformat(), "n": 0}


def _tried(st, name, done=False):
    """Count today's attempt at this company; done = read (fully, or cut short by the time limit with what it had)."""
    t = _tries(st, name)
    t["n"] = 99 if done else t["n"] + 1
    st["tries"][name] = t


def unfinished_today(tr, st=None) -> list:
    """Active companies today's scans haven't read yet and that still have tries left (see MAX_TRIES)."""
    import sheets
    st = st or load_state()
    out = []
    for w in sheets.read_watchlist(tr.wb):
        if not is_active(w) or not w.get("url"):
            continue
        name = w.get("company") or w["url"]
        if to_date(w.get("checked")) == today():
            continue
        if _tries(st, name)["n"] < MAX_TRIES:
            out.append(name)
    return out


DESC_CACHE = APP_DIR / "desc_cache.json"
DESC_KEEP_DAYS = 30


def _load_desc_cache() -> dict:
    try:
        data = json.loads(DESC_CACHE.read_text())
    except Exception:
        return {}
    cut = (today() - dt.timedelta(days=DESC_KEEP_DAYS)).isoformat()
    return {k: v for k, v in data.items() if isinstance(v, dict) and v.get("d", "") >= cut}


def _save_desc_cache(cache: dict):
    items = sorted(cache.items(), key=lambda kv: kv[1].get("d", ""), reverse=True)[:3000]
    try:
        safe_save.write_text(DESC_CACHE, json.dumps(dict(items)))
    except Exception:
        pass


def write_skipped(filtered: list):
    """app/debug/skipped.csv: every posting filtered in the last scan, with the reason and the posting's words."""
    import csv
    try:
        DEBUG_DIR.mkdir(exist_ok=True)
        with open(DEBUG_DIR / "skipped.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["Company", "Title", "Location", "Reason", "Posting's words", "Link"])
            for c in filtered:
                r = c["row"]
                w.writerow([r["company"], r["title"], r["location"], r.get("filtered"), c.get("evidence", ""), r["link"]])
    except Exception:
        pass


def write_titles(log: list):
    """app/debug/titles.csv: every posting the last scan read, and why it was or wasn't shown. Sort by Result in
    Excel to find titles your keywords miss ('no title keyword') or words that skip too much."""
    import csv
    try:
        DEBUG_DIR.mkdir(exist_ok=True)
        cur = DEBUG_DIR / "titles.csv"
        if cur.exists():
            cur.replace(DEBUG_DIR / "titles-previous.csv")  # the scan before, for comparing
        with open(cur, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["Company", "Title", "Location", "Posted", "Result", "Link"])
            for r in sorted(log, key=lambda r: (str(r[0]).lower(), str(r[4]), str(r[1]).lower())):
                w.writerow([r[0], r[1], r[2], r[3].isoformat() if isinstance(r[3], dt.date) else "", r[4], r[5]])
    except Exception:
        pass


def _log_unread(rows):
    """Why couldn't these postings be read? Ask each job board once more and save what it answered to
    app/debug/unread.txt (status code and the start of the reply), so the reader can be fixed."""
    if not rows:
        return
    out = []
    for r in rows[:40]:
        link = r["link"]
        try:
            u = urlparse(link)
            url = link
            if "myworkdayjobs.com" in u.netloc:
                parts = [p for p in u.path.split("/") if p]
                if "job" in parts:
                    i = parts.index("job")
                    site = [p for p in parts[:i] if not re.fullmatch(r"[a-z]{2}-[A-Z]{2}", p)][-1]
                    url = f"https://{u.netloc}/wday/cxs/{u.netloc.split('.')[0]}/{site}/job/{'/'.join(parts[i + 1:])}"
            resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}, timeout=20)
            snippet = re.sub(r"\s+", " ", resp.text[:300])
            out.append(f"{r.get('company')} | {r.get('title')}\n  {url}\n  -> {resp.status_code} {snippet}\n")
        except Exception as e:
            out.append(f"{r.get('company')} | {r.get('title')}\n  {link}\n  -> {type(e).__name__}: {e}\n")
        time.sleep(0.5)
    try:
        (APP_DIR / "debug").mkdir(exist_ok=True)
        (APP_DIR / "debug" / "unread.txt").write_text("\n".join(out))
        print(f"  (Saved what the sites answered for {len(out)} unread posting(s) to app/debug/unread.txt)")
    except OSError:
        pass
