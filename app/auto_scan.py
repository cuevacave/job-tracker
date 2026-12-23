"""Automatic daily scan, started by macOS (launchd). Turn it on or off with Auto Scan.command.

Once a day it scans every active Watchlist company, quietly, then shows a Mac notification with what it found.
The schedule calls it at 6:30 am and then every hour until 9:30 pm; after one successful run a day the later
calls do nothing. It never touches the workbook while Excel has it open: it just tries again an hour later.
Output goes to app/debug/auto_scan.log (and ~/Library/Logs/JobTracker-autoscan.log if the folder can't be read).

    app/.venv/bin/python app/auto_scan.py          scheduled run (skips if today's scan is done)
    app/.venv/bin/python app/auto_scan.py --now    run a scan now, even if one ran today
    app/.venv/bin/python app/auto_scan.py --catchup 60 [--company NAME]
                                                   Catch up (My Job Board > Settings): look back 60 days at every
                                                   active company (or one), with your current settings
My Job Board turns the schedule on and off with schedule_on() / schedule_off(), like Auto Scan.command.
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

import safe_save

APP = Path(__file__).resolve().parent
ROOT = APP.parent
STATE = APP / "auto_scan.json"
LOCK = APP / "auto_scan.lock"
EMAIL_LOCK = APP / "check_email.lock"  # Check Email is running: take turns (memory, and both save the workbook)
LOG = APP / "debug" / "auto_scan.log"
FALLBACK_LOG = Path.home() / "Library" / "Logs" / "JobTracker-autoscan.log"
KEEP_LINES = 3000
LABEL = "com.jobtracker.autoscan"
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
OUT_LOG = Path.home() / "Library" / "Logs" / "JobTracker-autoscan.out.log"
CATCHUP_START = "Catch-up started"


def _python() -> str:
    venv = APP / ".venv" / "bin" / "python"
    return str(venv) if venv.exists() else sys.executable


def _uid_target() -> str:
    return f"gui/{os.getuid()}"


def schedule_available() -> bool:
    """The daily scan schedule is a macOS feature (launchd)."""
    return sys.platform == "darwin"


def schedule_state() -> bool:
    """Is the automatic daily scan on (macOS launchd)?"""
    try:
        return subprocess.run(["launchctl", "print", f"{_uid_target()}/{LABEL}"], capture_output=True,
                              timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def schedule_on() -> tuple:
    """Turn the daily scan on: the same schedule Auto Scan.command sets up (6:30 am, then :30 each hour to 9:30 pm).
    Returns (ok, message)."""
    try:
        PLIST.parent.mkdir(parents=True, exist_ok=True)
        OUT_LOG.parent.mkdir(parents=True, exist_ok=True)
        hours = "".join(f"<dict><key>Hour</key><integer>{h}</integer><key>Minute</key><integer>30</integer></dict>"
                        for h in range(6, 22))
        PLIST.write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            f'<plist version="1.0"><dict><key>Label</key><string>{LABEL}</string>'
            f'<key>ProgramArguments</key><array><string>{_python()}</string><string>{APP / "auto_scan.py"}</string></array>'
            f'<key>WorkingDirectory</key><string>{APP}</string>'
            f'<key>StartCalendarInterval</key><array>{hours}</array>'
            f'<key>StandardOutPath</key><string>{OUT_LOG}</string><key>StandardErrorPath</key><string>{OUT_LOG}</string>'
            '<key>ProcessType</key><string>Background</string></dict></plist>\n')
        subprocess.run(["launchctl", "bootout", _uid_target(), str(PLIST)], capture_output=True, timeout=15)
        r = subprocess.run(["launchctl", "bootstrap", _uid_target(), str(PLIST)], capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as e:
        return False, f"Couldn't turn it on ({type(e).__name__}). Nothing changed."
    if r.returncode != 0:
        return False, "Couldn't turn it on (macOS refused). Nothing changed."
    return True, "On. It runs from 6:30 am each day."


def schedule_off() -> tuple:
    try:
        subprocess.run(["launchctl", "bootout", _uid_target(), str(PLIST)], capture_output=True, timeout=15)
        PLIST.unlink(missing_ok=True)
    except (OSError, subprocess.SubprocessError) as e:
        return False, f"Couldn't turn it off ({type(e).__name__})."
    return True, "Off. No scheduled scans."


def start_catchup(days: int, company: str = "") -> tuple:
    """Start a catch-up in the background (from My Job Board). Returns (ok, message)."""
    if lock_held():
        return False, "A scan is already running; try again when it's done (you'll get a notification)."
    cmd = [_python(), str(APP / "auto_scan.py"), "--catchup", str(int(days))] + (["--company", company] if company else [])
    try:
        OUT_LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(OUT_LOG, "a") as out:
            subprocess.Popen(cmd, cwd=str(APP), stdout=out, stderr=out, stdin=subprocess.DEVNULL, start_new_session=True)
    except OSError as e:
        return False, f"Couldn't start it ({type(e).__name__})."
    st = load()
    st["catchup"] = {"state": "starting", "started": dt.datetime.now().isoformat(timespec="seconds"),
                     "company": company or "", "days": int(days)}
    save(st)
    return True, "Started."


def catchup_progress() -> dict:
    """How far a catch-up got: companies read since it started, and the last line of its log."""
    try:
        lines = LOG.read_text(errors="replace").splitlines()[-1500:]
    except OSError:
        return {"done": 0, "last": ""}
    i = max((n for n, ln in enumerate(lines) if CATCHUP_START in ln), default=None)
    if i is None:
        return {"done": 0, "last": ""}
    import re
    rows = [ln for ln in lines[i + 1:] if re.match(r"^\[[^\]]+\]\s{2,}\S.*\([A-Za-z][\w ]*\): ", ln)]
    return {"done": len(rows), "last": re.sub(r"^\[[^\]]+\]\s+", "", rows[-1]) if rows else ""}


def catchup_main():
    """--catchup DAYS [--company NAME]: started from My Job Board. Like a run-now scan, but every company read looks
    back DAYS, and it doesn't count as today's daily scan."""
    args = sys.argv
    days = int(args[args.index("--catchup") + 1]) if len(args) > args.index("--catchup") + 1 else 60
    company = args[args.index("--company") + 1] if "--company" in args and len(args) > args.index("--company") + 1 else ""
    st = load()
    info = st.get("catchup") or {}
    info.update({"days": days, "company": company})

    def stop(text, note=None):
        info.update({"state": "error", "message": text, "finished": dt.datetime.now().isoformat(timespec="seconds")})
        st["catchup"] = info
        save(st)
        log(f"Catch-up didn't start: {text}")
        notify(note or text)

    if lock_held():
        return stop("a scan was already running", "A scan was already running; press Catch up again when it's done.")
    if lock_held(EMAIL_LOCK):
        return stop("Check Email was running", "Check Email is running; press Catch up again when it's done.")
    if excel_open():
        return stop("the tracker was open in Excel", "Close the tracker in Excel, then press Catch up again.")
    if not online():
        return stop("no internet connection", "Catch up needs an internet connection; try again when you're online.")
    LOCK.write_text(str(os.getpid()))
    awake = keep_awake()
    info.update({"state": "running", "started": dt.datetime.now().isoformat(timespec="seconds")})
    st["catchup"] = info
    save(st)
    t0 = time.time()
    log(f"{CATCHUP_START}: the last {days} days, {company or 'every active company'}.")
    buf = LiveLog(LOG)
    try:
        def no_questions(*a, **k):
            raise EOFError
        builtins.input = no_questions
        sys.path.insert(0, str(APP))
        with redirect_stdout(buf), redirect_stderr(buf):
            import common
            import watcher
            tr = common.Tracker()
            shown = watcher.run(tr, catchup=days, company=company or None)
            tr.save()
        buf.close()
        found = [r for r in shown if not r.get("filtered")]
        best = [r for r in found if r.get("loc_tier") in (1, 2)]
        mins = (time.time() - t0) / 60
        log(f"Catch-up finished in {mins:.0f} min: {len(found)} new match(es), {len(best)} in Tier 1-2, "
            f"{len(shown) - len(found)} greyed.")
        st = load()
        info.update({"state": "done", "finished": dt.datetime.now().isoformat(timespec="seconds"),
                     "found": len(found), "best": len(best), "greyed": len(shown) - len(found)})
        st["catchup"] = info
        save(st)
        notify(f"Catch-up done: {len(found)} new match(es), {len(best)} in Tier 1-2. See New Matches."
               if found else "Catch-up done: no new matching jobs.", "Job Tracker: catch-up")
        notify_short(shown, tr.s)
    except Exception:
        buf.close()
        log("The catch-up stopped with an error:\n" + traceback.format_exc())
        st = load()
        info.update({"state": "error", "message": "it stopped with an error (details: app/debug/auto_scan.log)",
                     "finished": dt.datetime.now().isoformat(timespec="seconds")})
        st["catchup"] = info
        save(st)
        notify("The catch-up hit an error. Details: app/debug/auto_scan.log")
    finally:
        trim_log()
        try:
            LOCK.unlink()
        except OSError:
            pass
        if awake:
            awake.terminate()


def notify_short(shown: list, s):
    """A separate notification when the scan found a short-window job that passes your filters."""
    try:
        import watcher
        note = watcher.short_window_note(shown, s)
    except Exception:
        note = ""
    if note:
        log(note)
        notify(note, "Job Tracker: closes soon")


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
    safe_save.write_text(STATE, json.dumps(st, indent=1))


def excel_open() -> bool:
    return any(ROOT.glob("~$Job_Tracker*.xlsx"))


def lock_held(lock: Path = None) -> bool:
    try:
        pid = int((lock or LOCK).read_text().strip())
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
    if "--catchup" in sys.argv:
        return catchup_main()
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
        notify("The automatic scan can't open your Job Tracker folder: allow Python in System Settings > Privacy & "
               "Security > Files and Folders.")
        return
    if st.get("last_done") == today and not now:
        return  # today's scan is done
    resume = st.get("partial") == today and not now  # finish the companies an earlier run today couldn't read
    if lock_held():
        return  # a scan is still running
    if lock_held(EMAIL_LOCK):
        log("Check Email is running; the scan waits its turn and tries again at :30.")
        if now:
            notify("Check Email is running, so the scan didn't start. Run it again when Check Email is done.")
        return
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
            try:  # once a day: how long do recent postings stay open? (informs the board, changes no job)
                import posting_days
                posting_days.check_recent()
            except Exception as e:
                print(f"  (Skipped checking how long postings stay open: {type(e).__name__})")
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
        notify_short(shown, tr.s)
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
