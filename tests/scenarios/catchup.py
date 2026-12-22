"""60-day first look, Catch up (all or one company), and the long-break record, through fake-site scans."""
import sys, os, json, datetime as dt, builtins
APP = sys.argv[1]; sys.path.insert(0, APP); os.chdir(APP)
import common, watcher, openpyxl
import scanner.postings
import scanner.sites.workday

TODAY = dt.date.today()
N = 80  # more than 'small company' (60), so the first look uses the window
def fake(sysname):
    def f(params, search):
        tag = abs(hash(json.dumps(params, sort_keys=True))) % 1000
        return [{"id": f"{tag}-{i}", "title": f"Mechanical Engineer {i:02}", "location": "Pittsburgh, PA",
                 "link": f"https://example.com/{tag}/{i}", "posted": TODAY - dt.timedelta(days=i)} for i in range(N)]
    return f
for k in list(watcher.FETCH):
    watcher.FETCH[k] = fake(k)
scanner.postings.fetch_descriptions = lambda cands: {}
scanner.sites.workday.workday_location = lambda pj: pj["location"]
builtins.input = lambda *a: ""
ok = True
def check(label, got, want):
    global ok
    good = got == want
    ok &= good
    print(("PASS " if good else "FAIL ") + label + (f": {got}" if good else f": got {got}, want {want}"))

def setup(active, checked_days_ago=None):
    """Only the first `active` Watchlist rows active; Last checked set (None = never); fresh scan state."""
    for f in ("watch_state.json",):
        if os.path.exists(f):
            os.remove(f)
    wb = openpyxl.load_workbook(common.WB_PATH)
    ws = wb["Watchlist"]; hdr = [c.value for c in ws[1]]
    ca, cc = hdr.index("Active") + 1, hdr.index("Last checked") + 1
    for r in range(2, ws.max_row + 1):
        ws.cell(r, ca).value = "Yes" if r - 2 < active else "No"
        ws.cell(r, cc).value = (dt.datetime.combine(TODAY - dt.timedelta(days=checked_days_ago), dt.time())
                                if checked_days_ago is not None else None)
    nm = wb["New Matches"]
    if nm.max_row > 1:
        nm.delete_rows(2, nm.max_row)
    for row in wb["Settings"].iter_rows(min_row=1, max_col=2):
        if row[0].value and str(row[0].value).startswith("Home"):
            row[1].value = "Pittsburgh, PA"
    wb.save(common.WB_PATH)
    return [c.value for c in ws[1]], [ws.cell(r, 1).value for r in range(2, 2 + active)]

def scan(**kw):
    tr = common.Tracker()
    found = watcher.run(tr, interactive=False, **kw)
    tr.save()
    return sorted(int(r["title"][-2:]) for r in found)

# 1. first scan of a company: the last 60 days (not 14)
setup(1)
ages = scan()
check("first scan reads the last 60 days", (len(ages), min(ages), max(ages)), (61, 0, 60))
check("window_for, first scan", watcher.window_for({"checked": None}, {}), (60, ""))
check("window_for, first scan with 30 set", watcher.window_for({"checked": None}, {"watch_first_days": 30}), (30, ""))

# 2. scanned yesterday: a normal scan only looks a few days back; Catch up gets the rest, without repeats
setup(1, checked_days_ago=1)
ages = scan()
d = max(ages)  # 3 for most sites; 14 on Workday's weekly keyword pass
check("daily scan after yesterday looks back only its window", (min(ages), d in (3, 14)), (0, True))
ages = scan(catchup=60)
check("catch-up: the rest of the 60 days, no repeats", (len(ages), min(ages), max(ages)), (60 - d, d + 1, 60))
check("second catch-up: nothing new", scan(catchup=60), [])

# 3. a long break: the scan records the gap; Catch up (all companies) clears it
setup(1, checked_days_ago=20)
scan()
gap = watcher.load_state().get("gap")
check("gap recorded", (gap or {}).get("companies"), 1)
scan(catchup=60)
check("gap cleared by Catch up", watcher.load_state().get("gap"), None)

# 4. Catch up for one company only
hdr, names = setup(2, checked_days_ago=1)
tr = common.Tracker()
found = watcher.run(tr, interactive=False, catchup=60, company=names[1])
tr.save()
check("one company only", sorted({r["company"] for r in found}), [names[1]])
print("ALL PASS" if ok else "SOME FAILED")
