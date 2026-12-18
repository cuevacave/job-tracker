"""The posting text of every job you've decided on (Add, Top pick, Skip, Interesting...), kept for good.

desc_cache.json forgets a posting after 30 days and decisions.csv has no text, so the words a ranker would learn
from would disappear. Each decision on My Job Board (and each job the scan clears for you) saves its job's text here,
once per job, keyed like decisions.csv's Key column. Jobs decided before this existed are filled in by backfill()
from the description cache, the workbook and app/saved_postings.

The file is app/decision_texts.jsonl.gz: compressed, one JSON line per job, only ever appended to. Personal data:
it's gitignored and never leaves your Mac."""
from __future__ import annotations

import datetime as dt
import gzip
import json
import threading
from pathlib import Path

APP = Path(__file__).resolve().parent
FILE = APP / "decision_texts.jsonl.gz"
MIN_LEN = 200                  # shorter text is an error page or a stub, not a posting
SKIP_ACTIONS = ("Later", "Restore", "Not a top pick", "Not applied")  # not decisions about the job itself
_LOCK = threading.Lock()
_MEM = {"mtime": None, "data": {}}


def load() -> dict:
    """{key: {"key", "link", "company", "title", "d", "src", "t"}}; the first text saved for a key wins."""
    try:
        mt = FILE.stat().st_mtime_ns
    except OSError:
        return {}
    if _MEM["mtime"] == mt:
        return _MEM["data"]
    out = {}
    try:
        with gzip.open(FILE, "rt", encoding="utf-8") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if isinstance(e, dict) and e.get("key") and e["key"] not in out:
                    out[e["key"]] = e
    except (OSError, EOFError):  # a write cut short at the end: keep what was read
        pass
    _MEM.update(mtime=mt, data=out)
    return out


def _write(entries: list):
    if not entries:
        return
    with gzip.open(FILE, "at", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")


def _entry(key, link, text, company, title, src) -> dict:
    return {"key": str(key), "link": str(link or ""), "company": company, "title": title,
            "d": dt.date.today().isoformat(), "src": src, "t": str(text)}


def keep(key, link, text, company=None, title=None, src="decision") -> bool:
    """Save one job's text, unless it's already saved or isn't a real posting. True when it was written."""
    if not key or not text or len(str(text)) < MIN_LEN:
        return False
    with _LOCK:
        if str(key) in load():
            return False
        _write([_entry(key, link, text, company, title, src)])
    return True


def text_for(key=None, link=None):
    """The kept text for a job, by its decisions.csv Key, else by its link. None when there's none."""
    data = load()
    if key and str(key) in data:
        return data[str(key)].get("t")
    if link:
        for e in data.values():
            if e.get("link") == link:
                return e.get("t")
    return None


def decided(decisions: list) -> dict:
    """{key: latest decision row} for the jobs you've decided on (Later and Restore don't count)."""
    out = {}
    for d in decisions:
        if d.get("Key") and d.get("Decision") not in SKIP_ACTIONS:
            out[d["Key"]] = d
    return out


def counts(decisions: list) -> tuple:
    """(jobs with kept text, jobs decided on)."""
    keys = decided(decisions)
    data = load()
    return sum(1 for k in keys if k in data), len(keys)


def _raw_cache(path: Path) -> dict:
    """desc_cache.json as it is on disk, old entries included (the scan's reader drops those past 30 days)."""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return {k: v.get("t") for k, v in data.items() if isinstance(v, dict) and v.get("t")}


def _saved_postings(folder: Path) -> dict:
    """{link: text} from app/saved_postings (the Interesting tab's copies): the text after the header lines."""
    out = {}
    for f in sorted(folder.glob("*.txt")) if folder.is_dir() else []:
        try:
            head, _, body = f.read_text(encoding="utf-8").partition("\n\n\n")
        except OSError:
            continue
        link = next((l[5:].strip() for l in head.splitlines() if l.startswith("Link:")), "")
        if link and body.strip():
            out.setdefault(link, body.strip())
    return out


def backfill(decisions: list, jobs=(), cache_file: Path = None, saved: Path = None) -> int:
    """Save the text of decided jobs that have none yet, from the description cache (old entries too), the
    workbook's descriptions and app/saved_postings. Safe to run any time; returns how many it added."""
    want = {k: d for k, d in decided(decisions).items() if k not in load()}
    if not want:
        return 0
    sources = [("cache", _raw_cache(cache_file or APP / "desc_cache.json")),
               ("workbook", {str(j.get("link")): j.get("description") for j in jobs or ()
                             if j.get("link") and j.get("description")}),
               ("saved_postings", _saved_postings(saved or APP / "saved_postings"))]
    new = []
    for k, d in want.items():
        link = d.get("Link") or ""
        for src, texts in sources:
            t = texts.get(link)
            if t and len(str(t)) >= MIN_LEN:
                new.append(_entry(k, link, t, d.get("Company"), d.get("Title"), src))
                break
    with _LOCK:
        have = load()
        new = [e for e in new if e["key"] not in have]
        _write(new)
    return len(new)
