"""Automatic daily scan, started by macOS (launchd). Turn it on or off with Auto Scan.command.

Once a day it scans every active Watchlist company, quietly, then shows a Mac notification with what it found.
The schedule calls it at 6:30 am and then every hour until 9:30 pm; after one successful run a day the later
calls do nothing. It never touches the workbook while Excel has it open: it just tries again an hour later.
Output goes to app/debug/auto_scan.log (and ~/Library/Logs/JobTracker-autoscan.log if the folder can't be read).

    app/.venv/bin/python app/auto_scan.py          scheduled run (skips if today's scan is done)
    app/.venv/bin/python app/auto_scan.py --now    run a scan now, even if one ran today
"""
from __future__ import annotations

import builtins
import datetime as dt
import io
import json
import os
import subprocess
import sys
import time
import traceback
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

APP = Path(__file__).resolve().parent
ROOT = APP.parent
STATE = APP / "auto_scan.json"
LOCK = APP / "auto_scan.lock"
LOG = APP / "debug" / "auto_scan.log"
FALLBACK_LOG = Path.home() / "Library" / "Logs" / "JobTracker-autoscan.log"
KEEP_LINES = 3000


def notify(msg: str, title: str = "Job Tracker"):
    msg, title = msg.replace('"', "'"), title.replace('"', "'")
    try:
        subprocess.run(["osascript", "-e", f'display notification "{msg}" with title "{title}"'],
                       timeout=10, capture_output=True)
    except Exception:
        pass


def log(text: str, path: Path = LOG):
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [f"[{stamp}] {l}" if l.strip() else l for l in text.rstrip().splitlines()]
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        old = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        path.write_text("\n".join((old + lines)[-KEEP_LINES:]) + "\n", encoding="utf-8")
    except OSError:
        if path != FALLBACK_LOG:
            log(text, FALLBACK_LOG)


class LiveLog(io.TextIOBase):
    """Everything the scan prints goes straight into the log file as it happens, so Auto Scan > 4 shows progress."""

    def __init__(self, path: Path):
        self.path, self.part = path, ""
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.f = open(path, "a", encoding="utf-8")
        except OSError:
            self.f = None

    def write(self, s):
        self.part += s
        while "\n" in self.part:
            line, self.part = self.part.split("\n", 1)
            if self.f and line.strip():
                self.f.write(f"[{dt.datetime.now():%H:%M}] {line}\n")
                self.f.flush()
        return len(s)

    def close(self):
        if self.part.strip() and self.f:
            self.f.write(self.part + "\n")
        if self.f:
            self.f.close()


def trim_log():
    try:
        lines = LOG.read_text(encoding="utf-8").splitlines()
        if len(lines) > KEEP_LINES:
            LOG.write_text("\n".join(lines[-KEEP_LINES:]) + "\n", encoding="utf-8")
    except OSError:
        pass


def load() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def save(st: dict):
    STATE.write_text(json.dumps(st, indent=1))


def excel_open() -> bool:
    return any(ROOT.glob("~$Job_Tracker*.xlsx"))


def lock_held() -> bool:
    try:
        pid = int(LOCK.read_text().strip())
        os.kill(pid, 0)  # still running?
        return True
    except (OSError, ValueError):
        return False


def online() -> bool:
    import requests
    for url in ("https://www.apple.com", "https://www.google.com"):
        try:
            requests.head(url, timeout=8)
            return True
        except requests.RequestException:
            continue
    return False


def _run(cmd, timeout=10) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout or ""
    except Exception:
        return ""


def mac_state() -> dict:
    """What macOS says right now: power source, battery %, lid, full or background wake, minutes since the
    keyboard/mouse was last used. None = couldn't tell."""
    import re
    ps = _run(["pmset", "-g", "ps"])
    ac = True if "AC Power" in ps else (False if "Battery Power" in ps else None)
    m = re.search(r"(\d+)%", ps)
    batt = int(m.group(1)) if m else None
    lid = _run(["ioreg", "-r", "-k", "AppleClamshellState", "-d", "4"])
    m = re.search(r'"AppleClamshellState"\s*=\s*(Yes|No)', lid)
    lid_closed = None if not m else m.group(1) == "Yes"
    caps = _run(["pmset", "-g", "systemstate"])
    m = re.search(r"Capabilities are:\s*(.*)", caps)
    full = None if not m else "Graphics" in m.group(1)  # a background ("dark") wake has no screen
    io_ = _run(["ioreg", "-c", "IOHIDSystem", "-d", "4"])
    m = re.search(r'"HIDIdleTime"\s*=\s*(\d+)', io_)
    idle = int(m.group(1)) / 1e9 if m else None
    return {"ac": ac, "batt": batt, "lid_closed": lid_closed, "full_wake": full, "idle": idle}


def describe(m: dict) -> str:
    def ago(sec):
        return "?" if sec is None else (f"{sec / 60:.0f} min ago" if sec < 5400 else f"{sec / 3600:.0f} h ago")
    power = {True: "plugged in", False: "on battery", None: "power unknown"}[m["ac"]]
    if m["batt"] is not None:
        power += f" {m['batt']}%"
    lid = {True: "lid closed", False: "lid open", None: "lid unknown"}[m["lid_closed"]]
    wake = {True: "screen awake", False: "background wake", None: "wake unknown"}[m["full_wake"]]
    return f"{power}, {lid}, {wake}, keyboard/mouse last used {ago(m['idle'])}"


def ok_to_scan(m: dict) -> tuple:
    """(True, '') to scan now, or (False, why). Runs with the lid open (plugged in, or on battery with 30% or more),
    or when someone used the Mac in the last 10 minutes (e.g. lid closed with a monitor and keyboard). Waits with
    the lid closed otherwise: macOS sleeps through the scan then, even plugged in (Dec 1: asleep 229 of 355 min).
    Lid closed with no screen on always waits: the Mac's own scheduled wake counts as "keyboard/mouse used" a few
    minutes earlier, which let a lid-closed scan through on Dec 2 (asleep 285 of 325 min)."""
    if m["lid_closed"] and m["full_wake"] is not True:
        return False, "the lid is closed (the Mac sleeps through a scan then, even plugged in)"
    if m["idle"] is not None and m["idle"] < 600:
        return True, ""
    if m["ac"] is None and m["idle"] is None:
        return True, ""  # can't tell: don't block the scan
    if m["lid_closed"]:
        return False, "the lid is closed (the Mac sleeps through a scan then, even plugged in)"
    if m["ac"]:
        return True, ""
    if m["batt"] is not None and m["batt"] < 30:
        return False, "the battery is below 30%"
    return True, ""


def wake_fully():
    """On battery with nobody at the Mac it may be half-asleep (screen off, about to doze). Tell macOS someone's
    here (the screen comes on for a moment) so the keep-awake hold takes effect."""
    _run(["caffeinate", "-u", "-t", "2"], timeout=10)


def keep_awake():
    """Hold off sleep while the scan runs (macOS's caffeinate: idle sleep always, system sleep when plugged in).
    Ends by itself when this program does. With the lid closed on battery macOS sleeps anyway."""
    try:
        return subprocess.Popen(["caffeinate", "-i", "-s", "-w", str(os.getpid())],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        return None


def sleep_report(t0: float, t1: float) -> str:
    """From macOS's power log: did the Mac sleep while the scan ran? '' if it didn't (or the log can't be read)."""
    import re
    out = _run(["pmset", "-g", "log"], timeout=60)
    a = dt.datetime.fromtimestamp(t0).strftime("%Y-%m-%d %H:%M:%S")
    b = dt.datetime.fromtimestamp(t1).strftime("%Y-%m-%d %H:%M:%S")
    n, secs = 0, 0
    for line in out.splitlines():
        if len(line) < 19 or not (a <= line[:19] <= b) or "Entering Sleep state" not in line:
            continue
        n += 1
        m = re.search(r"(\d+) secs\s*$", line)
        secs += int(m.group(1)) if m else 0
    if not n:
        return ""
    return f" The Mac went to sleep {n} time(s) during the scan ({secs / 60:.0f} min asleep), which slows it down."


def main():
    flag = Path.home() / "Library" / "Application Support" / "JobTracker" / "run-now"  # set by Auto Scan.command
    fresh = False
    if flag.exists():  # "run now" from Auto Scan.command; a press older than 15 min (made while a scan was already
        try:           # running, so launchd couldn't start another) is stale and must not start a surprise scan later
            fresh = time.time() - flag.stat().st_mtime < 900 and not lock_held()
            flag.unlink()
        except OSError:
            pass
    now = "--now" in sys.argv or fresh
    today = dt.date.today().isoformat()
    try:
        st = load()
        ROOT.joinpath("Job_Tracker.xlsx").stat()
    except PermissionError:
        log("macOS didn't let the scheduled scan open the Job Tracker folder. Allow Python in System Settings > "
            "Privacy & Security > Files and Folders (or Full Disk Access).", FALLBACK_LOG)
        notify("The automatic scan can't open your Job Tracker folder. Open Auto Scan.command for the fix.")
        return
    if st.get("last_done") == today and not now:
        return  # today's scan is done
    resume = st.get("partial") == today and not now  # finish the companies an earlier run today couldn't read
    if lock_held():
        return  # a scan is still running
    if excel_open():
        if st.get("excel_warned") != today:
            log("The tracker is open in Excel; skipped. Trying again in an hour.")
            notify("Close the tracker in Excel so the daily scan can run (it tries again every hour).")
            st["excel_warned"] = today
            save(st)
        return

    awake = keep_awake()  # first, before the checks: an idle Mac can doze off within seconds of a scheduled wake
    m = mac_state()
    go, why = ok_to_scan(m)
    if not now and not go:
        log(f"Waiting: {why} ({describe(m)}). Tries again at :30 past each hour, until 9:30 pm.")
        if awake:
            awake.terminate()
        return
    if not m["ac"] and not (m["idle"] is not None and m["idle"] < 600):
        wake_fully()
    if not online():
        log("No internet connection (the Mac may have just woken up); trying again in an hour.")
        return

    LOCK.write_text(str(os.getpid()))
    t0 = time.time()
    log(("Finishing today's scan" if resume else "Scan started") + (" (run now)" if now else "") + f" ({describe(m)}).")
    buf = LiveLog(LOG)
    try:
        def no_questions(*a, **k):
            raise EOFError  # never wait for an answer nobody is there to give
        builtins.input = no_questions
        sys.path.insert(0, str(APP))
        with redirect_stdout(buf), redirect_stderr(buf):
            import common
            import linkcheck
            import watcher
            tr = common.Tracker()
            shown = watcher.run(tr, resume=resume)
            try:  # weekly: every saved job; other days: the top of your apply order
                top = int(common.num(tr.s.get("linkcheck_top"), 15))
                if linkcheck.due():
                    linkcheck.expire_closed(tr)
                elif top > 0:
                    linkcheck.expire_closed(tr, limit=top)
            except Exception as e:
                print(f"  (Skipped the open-posting check: {type(e).__name__})")
            tr.save()
            left = watcher.unfinished_today(tr)
        found = [r for r in shown if not r.get("filtered")]
        best = [r for r in found if r.get("loc_tier") in (1, 2)]
        mins = (time.time() - t0) / 60
        buf.close()
        more = (f" {len(left)} compan{'ies' if len(left) != 1 else 'y'} couldn't be read ({', '.join(left[:6])}"
                f"{'...' if len(left) > 6 else ''}); trying {'them' if len(left) != 1 else 'it'} again at :30."
                if left else "")
        log(f"Scan finished in {mins:.0f} min: {len(found)} new match(es), {len(best)} in Tier 1-2, "
            f"{len(shown) - len(found)} greyed." + sleep_report(t0, time.time()) + more)
        if left:  # not done for the day: the next hourly run reads just those
            st.update({"partial": today, "last_found": len(found), "last_minutes": round(mins, 1)})
        else:
            st.update({"last_done": today, "last_found": len(found), "last_minutes": round(mins, 1)})
            st.pop("partial", None)
        save(st)
        if found:
            top = ", ".join(f"{r['company']}" for r in (best or found)[:3])
            notify(f"{len(found)} new match(es), {len(best)} in Tier 1-2: {top}... See New Matches.",
                   "Job Tracker: new jobs")
        elif not left:
            notify("Daily scan done: no new matching jobs today.")
        if left:
            notify(f"{len(left)} compan{'ies' if len(left) != 1 else 'y'} couldn't be read; "
                   f"{'they are' if len(left) != 1 else 'it is'} tried again at :30.", "Job Tracker: scan not finished")
    except Exception:
        buf.close()
        log("The scan stopped with an error:\n" + traceback.format_exc())
        notify("The daily scan hit an error. Details: app/debug/auto_scan.log")
    finally:
        trim_log()
        try:
            LOCK.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    main()
