"""Record one real scan's site responses, then replay them to compare two versions of the code in minutes.

For restructuring: the same recording must give the same New Matches, Watchlist results, saved state and logs.
Everything runs in a scratch copy; the installed folder is only read (record writes just the tape folder you name).
The tape holds real postings and your settings: keep it in app/debug (gitignored), never in the repo.

  python tests/tools/scan_replay.py record  --data "<installed folder>" --code app --tape "<folder>"
  python tests/tools/scan_replay.py replay  --tape "<folder>" --code <app folder> --mode weekly --out <folder>
  python tests/tools/scan_replay.py compare <old out folder> <new out folder>

Modes: weekly (as recorded, plus a Max Tier on some companies), daily, catchup, resume, deep:<part of a company
name>, area:<part of an area name>.
Run both versions on the same day: "today" is the real date.
"""
from __future__ import annotations

import argparse
import datetime as dt
import difflib
import json
import pickle
import re
import shutil
import sys
import tempfile
import threading
import time
import zlib
from collections import defaultdict
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

DATA = ["Job_Tracker.xlsx"] + [f"app/{n}" for n in (
    "watch_state.json", "state.json", "desc_cache.json", "places.json", "posting_days.json", "autoclear.json",
    "review_pending.json", "decisions.csv", "decision_texts.jsonl.gz")]
FORGET_DAYS = 14


# ------------------------------------------------------------------ the tape
def key_of(method, url, params, body) -> str:
    u = urlsplit(url)
    q = parse_qsl(u.query, keep_blank_values=True)
    if params:
        q += [(k, str(v)) for k, v in (params.items() if hasattr(params, "items") else params) if v is not None]
    return f"{method.upper()} {urlunsplit((u.scheme, u.netloc.lower(), u.path, urlencode(sorted(q)), ''))}" + \
        (f" {json.dumps(body, sort_keys=True)}" if body is not None else "")


def recorder(path):
    import requests
    real, lock, f = requests.Session.request, threading.Lock(), open(path, "ab")

    def request(self, method, url, params=None, **kw):
        k = key_of(method, url, params, kw.get("json"))
        try:
            r = real(self, method, url, params=params, **kw)
            rec = {"status": r.status_code, "url": r.url, "enc": r.encoding, "headers": dict(r.headers),
                   "body": zlib.compress(r.content)}
        except requests.RequestException as e:
            rec = {"error": type(e).__name__}
            raise
        finally:
            if "rec" in locals():
                with lock:
                    pickle.dump((k, rec), f)
                    f.flush()
        return r
    requests.Session.request = request


class Player:
    """Answers every request from the tape. A request that isn't on it fails as a lost connection, and is listed."""
    def __init__(self, path):
        self.tape, self.pos, self.lock = defaultdict(list), defaultdict(int), threading.Lock()
        self.asked, self.missing = [], []
        with open(path, "rb") as f:
            while True:
                try:
                    k, rec = pickle.load(f)
                except (EOFError, pickle.UnpicklingError):
                    break
                self.tape[k].append(rec)

    def install(self):
        import requests
        player = self

        def request(self, method, url, params=None, **kw):
            k = key_of(method, url, params, kw.get("json"))
            with player.lock:
                player.asked.append(k)
                recs = player.tape.get(k)
                if not recs:
                    player.missing.append(k)
                    raise requests.ConnectionError("not on the tape")
                rec = recs[min(player.pos[k], len(recs) - 1)]  # asked again: the next answer, then the last one
                player.pos[k] += 1
            if "error" in rec:
                raise getattr(requests.exceptions, rec["error"], requests.ConnectionError)("as recorded")
            r = requests.Response()
            r.status_code, r.url, r.encoding = rec["status"], rec["url"], rec["enc"]
            r.headers.update(rec["headers"])
            r._content, r._content_consumed = zlib.decompress(rec["body"]), True
            return r
        requests.Session.request = request


# ------------------------------------------------------------------ the scratch copy
def scratch(code: Path, data: Path) -> Path:
    root = Path(tempfile.mkdtemp(prefix="scan-replay-")) / "Job Tracker"
    shutil.copytree(code, root / "app", ignore=lambda d, names: [n for n in names if n in (
        ".venv", "__pycache__", "backups", "debug", "saved_postings", "accounts.json") or n.endswith((".json", ".csv", ".gz", ".lock"))])
    for name in DATA:
        if (data / name).exists():
            shutil.copy(data / name, root / name)
    (root / "app" / "debug").mkdir(exist_ok=True)
    return root


def set_up(root: Path, mode: str):
    """The starting point: recent matches forgotten, so there's plenty to find again."""
    import common
    import openpyxl
    import sheets
    today = dt.date.today()
    cut = (today - dt.timedelta(days=FORGET_DAYS)).isoformat()
    wsp, dcp = root / "app/watch_state.json", root / "app/desc_cache.json"
    st = json.loads(wsp.read_text())
    st["seen"] = {k: v for k, v in st["seen"].items() if v < cut}
    for i, co in enumerate(st.get("co", {}).values()):
        if mode in ("daily", "resume"):
            co["kw_pass"] = (today - dt.timedelta(days=1)).isoformat()
        else:
            co.pop("kw_pass", None)
            if i % 12 == 0:
                co.pop("order_checked", None)  # a few monthly whole-board reads
    st.pop("tries", None)
    wsp.write_text(json.dumps(st))
    dc = json.loads(dcp.read_text())  # a third of the saved descriptions are read again
    dcp.write_text(json.dumps({k: v for k, v in dc.items() if zlib.crc32(k.encode()) % 3}))

    wb = openpyxl.load_workbook(common.WB_PATH)
    wl = sheets.read_watchlist(wb)
    firsts = set()
    for i, w in enumerate(wl):
        if w.get("system") == "Arup":
            w["active"] = "Yes"
        gap = 1 if mode in ("daily", "resume") else (20 if i % 9 == 0 else 10)
        w["checked"] = today - dt.timedelta(days=gap)
        if mode != "live" and i % 3 == 0:
            w["max_tier"] = 1 + i % 4  # rules your own Watchlist may not use, so a replay covers them too
        if mode == "resume" and i % 2:
            w["checked"] = today
        if w.get("system") in ("Greenhouse", "Ashby") and w["system"] not in firsts and str(w.get("active") or "Yes").lower().startswith("y"):
            firsts.add(w["system"])
            w["checked"] = None  # a first scan, at two sites that hand over their whole list anyway
    sheets.write_watchlist(wb, wl)
    nm = [r for r in sheets.read_new_matches(wb) if str(common.to_date(r.get("found")) or "") < cut]
    sheets.write_new_matches(wb, nm, n_new=0)
    wb.save(common.WB_PATH)


class Tee:
    def __init__(self, *outs):
        self.outs = outs

    def write(self, s):
        for o in self.outs:
            o.write(s)

    def flush(self):
        for o in self.outs:
            o.flush()


def scan(root: Path, mode: str, out: Path, player=None):
    import common
    import sheets
    import watcher
    out.mkdir(parents=True, exist_ok=True)
    kw = {"catchup": {"catchup": FORGET_DAYS}, "resume": {"resume": True}}.get(mode, {})
    if mode.startswith("deep:"):
        kw = {"deep": mode[5:]}
    if mode.startswith("area:"):
        kw = {"area": mode[5:]}
    tr = common.Tracker()
    log, real = open(out / "log.txt", "w"), sys.stdout
    sys.stdout = Tee(real, log)
    t0 = time.time()
    try:
        found = watcher.run(tr, interactive=False, **kw)
    finally:
        sys.stdout = real
        log.close()
    text = re.sub(r"[\[(]\d+s[\])]", "[s]", (out / "log.txt").read_text())
    (out / "log.txt").write_text(text)

    def dump(name, obj):
        (out / name).write_text(json.dumps(obj, indent=1, default=str, sort_keys=True))
    dump("found.json", found)
    dump("new_matches.json", sheets.read_new_matches(tr.wb))
    dump("watchlist.json", sheets.read_watchlist(tr.wb))
    app = root / "app"
    for name in ("watch_state.json", "posting_days.json", "autoclear.json", "desc_cache.json"):
        if (app / name).exists():
            text = (app / name).read_text()
            if name == "autoclear.json":
                text = re.sub(r"\d\d:\d\d", "", text)
            dump(name, json.loads(text))
    for name in ("debug/titles.csv", "debug/skipped.csv"):
        shutil.copy(app / name, out / Path(name).name)
    if (app / "decisions.csv").exists():
        (out / "decisions.csv").write_text(re.sub(r"\d\d:\d\d(:\d\d)?", "", (app / "decisions.csv").read_text("utf-8-sig")))
    if player:
        (out / "requests.txt").write_text("\n".join(sorted(player.asked)) + "\n")
        (out / "not_on_tape.txt").write_text("\n".join(sorted(player.missing)) + "\n")
    real_n = sum(1 for r in found if not r.get("filtered"))
    print(f"\n[{mode}] {len(found)} found ({real_n} matches), {len((out / 'titles.csv').read_text().splitlines()) - 1} postings read"
          + (f", {len(player.asked)} requests, {len(player.missing)} not on the tape" if player else "") + f", {time.time() - t0:.0f}s")


# ------------------------------------------------------------------ commands
def record(a):
    tape = Path(a.tape)
    if (tape / "tape.pickle").exists():
        sys.exit("There's already a recording there.")
    for name in DATA:  # the untouched starting point
        if (Path(a.data) / name).exists():
            (tape / "start" / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(Path(a.data) / name, tape / "start" / name)
    root = scratch(Path(a.code), tape / "start")
    sys.path.insert(0, str(root / "app"))
    set_up(root, "live")
    recorder(tape / "tape.pickle")  # before watcher is imported, so its time limit wraps the recorder
    scan(root, "live", tape / "live")
    shutil.rmtree(root.parent)


def replay(a):
    import concurrent.futures
    root = scratch(Path(a.code), Path(a.tape) / "start")
    sys.path.insert(0, str(root / "app"))
    set_up(root, a.mode)
    player = Player(Path(a.tape) / "tape.pickle")
    player.install()
    time.sleep = lambda s: None
    concurrent.futures.as_completed = list  # companies finish in Watchlist order, every time
    scan(root, a.mode, Path(a.out), player)
    shutil.rmtree(root.parent)


def compare(a):
    old, new = Path(a.old), Path(a.new)
    names = sorted({p.name for d in (old, new) for p in d.iterdir()})
    bad = 0
    for n in names:
        x, y = [(d / n).read_text().splitlines() if (d / n).exists() else ["(no file)"] for d in (old, new)]
        if x == y:
            print(f"  same       {n} ({len(x):,} lines)")
            continue
        bad += 1
        diff = [l for l in difflib.unified_diff(x, y, lineterm="", n=0) if not l.startswith(("---", "+++", "@@"))] \
            if len(x) + len(y) < 60000 else sorted(set(x) ^ set(y)) or ["(same lines, other order)"]
        print(f"  DIFFERENT  {n}: {len(diff)} lines")
        for l in diff[:8]:
            print("     ", l[:220])
    print("ALL SAME" if not bad else f"{bad} FILE(S) DIFFER")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(required=True)
    p = sub.add_parser("record")
    p.set_defaults(fn=record)
    for x in ("--data", "--code", "--tape"):
        p.add_argument(x, required=True)
    p = sub.add_parser("replay")
    p.set_defaults(fn=replay)
    for x in ("--tape", "--code", "--mode", "--out"):
        p.add_argument(x, required=True)
    p = sub.add_parser("compare")
    p.set_defaults(fn=compare)
    p.add_argument("old")
    p.add_argument("new")
    a = ap.parse_args()
    a.fn(a)
