import sys, os, time, random, datetime as dt, builtins, json
APP = sys.argv[1]; sys.path.insert(0, APP); os.chdir(APP)
import common, sheets, watcher, openpyxl
import scanner.postings
import scanner.sites.workday
from requests import Timeout
# 1. a new civil user fills in the yellow cells
wb = openpyxl.load_workbook(common.WB_PATH)
labels = {k[0]: k[1] for k in common.SETTINGS}
want = {"home_city": "Pittsburgh, PA", "my_years": 0, "min_pay": 60000, "fit_keywords": "Civil 3D, stormwater, site design, AutoCAD, grading"}
ws = wb["Settings"]
for row in ws.iter_rows(min_row=1, max_col=2):
    for k, v in want.items():
        if row[0].value == labels.get(k):
            row[1].value = v
wl = wb["Watchlist"]
for r in range(2, 7):
    wl.cell(r, 4).value = "Yes"
wb.save(common.WB_PATH)
# 2. a scan with fake sites
today = dt.date.today()
TITLES = ["Civil Engineer I", "Water Resources EIT", "Structural Engineer", "Senior Civil Engineer", "Mechanical Engineer",
          "Associate, Civil Engineering", "Software Engineer", "Civil Engineering Intern", "Land Development Engineer", "Transportation Engineer II"]
PLACES = ["Pittsburgh, PA", "Cranberry Township, PA", "Denver, CO", "Austin, TX", "Remote"]
def fake(sysname):
    def f(params, search):
        h = abs(hash(json.dumps(params, sort_keys=True))) % 1000
        time.sleep(0.05)
        return [{"id": f"{h}-{i}", "title": TITLES[i % len(TITLES)], "location": PLACES[(h + i) % len(PLACES)],
                 "link": f"https://example.com/{h}/{i}", "posted": today - dt.timedelta(days=i % 4)} for i in range(10)]
    return f
for k in list(watcher.FETCH):
    watcher.FETCH[k] = fake(k)
scanner.postings.fetch_descriptions = lambda cands: {}
scanner.sites.workday.workday_location = lambda pj: pj["location"]
builtins.input = lambda *a: ""
tr = common.Tracker()
found = watcher.run(tr, interactive=False)
tr.save()
print("scan found", len(found), "| real:", sum(1 for r in found if not r.get("filtered")))
for r in found[:14]:
    print("   ", r["company"][:12], "|", r["title"][:30], "|", r["location"], "| tier", r.get("loc_tier"), "|", str(r.get("filtered") or "")[:50])
