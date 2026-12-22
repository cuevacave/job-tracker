"""auto_scan: --catchup run end to end (fake sites), starting it from the board, progress, schedule on/off."""
import sys, os, json, datetime as dt, builtins, subprocess, tempfile, pathlib
APP = sys.argv[1]; sys.path.insert(0, APP); os.chdir(APP)
import common, watcher, auto_scan, openpyxl
import scanner.postings
import scanner.sites.workday

TODAY = dt.date.today()
def fake(sysname):
    def f(params, search):
        tag = abs(hash(json.dumps(params, sort_keys=True))) % 1000
        return [{"id": f"{tag}-{i}", "title": f"Mechanical Engineer {i:02}", "location": "Pittsburgh, PA",
                 "link": f"https://example.com/{tag}/{i}", "posted": TODAY - dt.timedelta(days=i)} for i in range(80)]
    return f
for k in list(watcher.FETCH):
    watcher.FETCH[k] = fake(k)
scanner.postings.fetch_descriptions = lambda cands: {}
scanner.sites.workday.workday_location = lambda pj: pj["location"]
notes = []
auto_scan.notify = lambda m, title="Job Tracker": notes.append(m)
auto_scan.online = lambda: True
auto_scan.excel_open = lambda: False
auto_scan.keep_awake = lambda: None
ok = True
def check(label, got, want):
    global ok
    good = got == want
    ok &= good
    print(("PASS " if good else "FAIL ") + label + (f": {got}" if good else f": got {got}, want {want}"))

# one active company, scanned yesterday
if os.path.exists("watch_state.json"):
    os.remove("watch_state.json")
wb = openpyxl.load_workbook(common.WB_PATH); ws = wb["Watchlist"]; hdr = [c.value for c in ws[1]]
for r in range(2, ws.max_row + 1):
    ws.cell(r, hdr.index("Active") + 1).value = "Yes" if r == 2 else "No"
    ws.cell(r, hdr.index("Last checked") + 1).value = dt.datetime.combine(TODAY - dt.timedelta(days=1), dt.time())
wb.save(common.WB_PATH)

# 1. the catch-up run itself
sys.argv = ["auto_scan.py", "--catchup", "60"]
auto_scan.main()
st = auto_scan.load()
cu = st.get("catchup") or {}
check("catch-up finished", cu.get("state"), "done")
check("found postings from the 60 days", cu.get("found", 0) > 40, True)
check("not counted as today's daily scan", st.get("last_done") == TODAY.isoformat(), False)
check("lock released", auto_scan.LOCK.exists(), False)
check("notification", bool(notes) and notes[-1].startswith("Catch-up done"), True)
prog = auto_scan.catchup_progress()
check("progress: 1 company read", prog["done"], 1)

# 2. refused when a scan is running / Excel is open
auto_scan.LOCK.write_text(str(os.getpid()))
check("start refused while a scan runs", auto_scan.start_catchup(60)[0], False)
auto_scan.LOCK.unlink()
auto_scan.excel_open = lambda: True
sys.argv = ["auto_scan.py", "--catchup", "60"]
auto_scan.main()
check("Excel open: stops with a message", (auto_scan.load()["catchup"]["state"], notes[-1][:20]), ("error", "Close the tracker in"))
auto_scan.excel_open = lambda: False

# 3. starting it from the board: the background command
calls = []
class FakePopen:
    def __init__(self, cmd, **kw):
        calls.append((cmd, kw))
real_popen = subprocess.Popen
subprocess.Popen = FakePopen
okk, msg = auto_scan.start_catchup(60, "SpaceX")
subprocess.Popen = real_popen
check("start: command", calls and calls[0][0][1:] == [str(auto_scan.APP / "auto_scan.py"), "--catchup", "60", "--company", "SpaceX"], True)
check("start: detached", calls and calls[0][1].get("start_new_session"), True)
check("start: state", auto_scan.load()["catchup"]["state"], "starting")

# 4. schedule on/off: the same plist as Auto Scan.command
tmp = pathlib.Path(tempfile.mkdtemp())
auto_scan.PLIST = tmp / "com.jobtracker.autoscan.plist"
auto_scan.OUT_LOG = tmp / "out.log"
ran = []
real_run = subprocess.run
subprocess.run = lambda cmd, **kw: (ran.append(cmd), subprocess.CompletedProcess(cmd, 0, b"", b""))[1]
okk, msg = auto_scan.schedule_on()
plist = auto_scan.PLIST.read_text()
check("on: ok", okk, True)
check("on: 6:30 then hourly to 21:30", (plist.count("<key>Minute</key><integer>30</integer>"), "<integer>6</integer>" in plist, "<integer>21</integer>" in plist), (16, True, True))
check("on: runs auto_scan.py from the app folder", str(auto_scan.APP / "auto_scan.py") in plist and f"<string>{auto_scan.APP}</string>" in plist, True)
check("on: launchctl bootstrap", any(c[:2] == ["launchctl", "bootstrap"] for c in ran), True)
okk, msg = auto_scan.schedule_off()
check("off: plist removed", auto_scan.PLIST.exists(), False)
subprocess.run = real_run
print("ALL PASS" if ok else "SOME FAILED")
