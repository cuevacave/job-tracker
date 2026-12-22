"""Newest-first reads that stopped too early (Dec 2026), with fake pages:
- a Workday board made of two newest-first lists back to back (KLA, Blue Origin, BD): read to the end, remembered,
  and forgotten again when a monthly check finds it in date order;
- a Workday read cut short by the page limit: the keyword searches still run on a daily scan;
- Apple pages that read as fewer than 15 jobs (one job listed for several teams): not taken as the last page."""
import sys, os, json, datetime as dt, builtins
APP = sys.argv[1]; sys.path.insert(0, APP); os.chdir(APP)
import common, watcher, openpyxl
import scanner.net
import scanner.postings
import scanner.sites.apple
import scanner.sites.workday
import time

TODAY = dt.date.today()
ok = True
def check(label, got, want):
    global ok
    good = got == want
    ok &= good
    print(("PASS " if good else "FAIL ") + label + (f": {got}" if good else f": got {got}, want {want}"))

def said(age):
    return "Posted Today" if age == 0 else "Posted 30+ Days Ago" if age >= 30 else f"Posted {age} Days Ago"

def board(*lists):
    """Postings for a fake board: each list is [(title, age), ...], already newest first; lists are put back to back."""
    out = []
    for n, lst in enumerate(lists):
        for i, (title, age) in enumerate(lst):
            out.append({"externalPath": f"/job/Pittsburgh-PA/{title.replace(' ', '-')}_L{n}-{i}", "title": title,
                        "locationsText": "Pittsburgh, PA", "postedOn": said(age)})
    return out

# list 1: 30 recent jobs, then 60 "30+ days"; list 2 starts over: 25 recent jobs, then 20 old ones
SPLIT = board([("Quality Engineer", i // 12) for i in range(30)] + [("Old Role", 40)] * 60,
              [("Mechanical Engineer", i // 10) for i in range(25)] + [("Old Role", 40)] * 20)
SORTED = board([("Quality Engineer", i // 12) for i in range(30)] + [("Old Role", 40)] * 70)
BOARD, CALLS = {"posts": SPLIT}, []
def fake_wd_post(p, url, body):
    CALLS.append(body)
    posts = BOARD["posts"]
    if body["searchText"]:  # a keyword search: relevance order, so any age
        posts = [j for j in posts if body["searchText"].lower() in j["title"].lower()]
    return {"total": len(posts), "jobPostings": posts[body["offset"]:body["offset"] + body["limit"]]}
scanner.sites.workday.wd_post = fake_wd_post
time.sleep = lambda s: None
P = {"host": "kla.wd1.myworkdayjobs.com", "tenant": "kla", "site": "Search"}

def read(posts, window=3, full=False, walk_only=True, terms=("mechanical",)):
    BOARD["posts"] = posts
    CALLS.clear()
    watcher.CTX.window_days, watcher.CTX.walk_only, watcher.CTX.full_read = window, walk_only, full
    watcher.CTX.d = {"note": {}, "board": {}, "walk": {}, "order": {}}
    got = watcher.fetch_workday(P, list(terms))
    recent = sorted(j["id"] for j in got if (TODAY - j["posted"]).days <= window)
    return recent, watcher.ORDER.get("Workday"), [c["searchText"] for c in CALLS if c["searchText"]]

ALL_RECENT = sorted(j["externalPath"] for j in SPLIT if watcher.workday_posted(j["postedOn"]) >= TODAY - dt.timedelta(days=3))

# --- the old way (stop after two old pages) misses list 2: that's what a board thought to be in date order still does
recent, order, kw = read(SPLIT)
check("normal read stops in list 1's old tail", (len(recent), order, kw), (30, None, []))
check("...and misses list 2's recent jobs", len(ALL_RECENT) - len(recent), 25)

# --- the monthly check (full read): every recent job, and the board is marked as not in date order
recent, order, kw = read(SPLIT, full=True)
check("full read finds every recent job", recent, ALL_RECENT)
check("full read: board not in date order", order, "unsorted")
check("full read reached the end: no keyword searches on a daily scan", kw, [])

# --- a first scan (60-day window: nothing counts as old) still sees the board start over
recent, order, kw = read(SPLIT, window=60, full=True)
check("first scan: board not in date order", order, "unsorted")

# --- a board in date order: read to the end, marked sorted
recent, order, kw = read(SORTED, full=True)
check("sorted board read to the end", (len(CALLS), order), (6, "sorted"))
recent, order, kw = read(SORTED)
check("sorted board, normal read: stops after two old pages", (len(CALLS), order), (4, None))

# --- a full read cut short by the page limit: not complete, so the keyword searches run on a daily scan
scanner.sites.workday.WORKDAY_WALK_PAGES, keep_pages = 3, scanner.sites.workday.WORKDAY_WALK_PAGES
recent, order, kw = read(SPLIT, full=True)
scanner.sites.workday.WORKDAY_WALK_PAGES = keep_pages
check("cut short by the page limit: keyword searches run", kw, ["mechanical"] * 2)
check("...and they find list 2's matching recent jobs", len([r for r in recent if "Mechanical" in r]), 25)
check("cut short before any restart: taken as in date order", order, "sorted")

# --- a board bigger than the page limit (Abbott, Hitachi Rail) but in date order: one full read, then normal reads
scanner.sites.workday.WORKDAY_WALK_PAGES = 4
recent, order, kw = read(SORTED, full=True)
scanner.sites.workday.WORKDAY_WALK_PAGES = keep_pages
check("big board in date order: marked sorted, so it isn't read to the limit every scan", order, "sorted")
check("...and its window was covered, so no keyword searches on a daily scan", kw, [])

# --- through a real scan: remembered in watch_state.json, read to the end each scan, forgotten when sorted again
scanner.postings.fetch_descriptions = lambda cands: {}
scanner.sites.workday.workday_location = lambda pj: pj["location"]
builtins.input = lambda *a: ""
for f in ("watch_state.json",):
    if os.path.exists(f):
        os.remove(f)
wb = openpyxl.load_workbook(common.WB_PATH)
ws = wb["Watchlist"]; hdr = [c.value for c in ws[1]]
ca, cl, cc, cf = (hdr.index(h) + 1 for h in ("Active", "Careers link", "Last checked", "Feed (auto)"))
for r in range(2, ws.max_row + 1):
    ws.cell(r, ca).value = "Yes" if r == 2 else "No"
ws.cell(2, cl).value = "https://kla.wd1.myworkdayjobs.com/Search"
ws.cell(2, cc).value = dt.datetime.combine(TODAY - dt.timedelta(days=1), dt.time())
ws.cell(2, cf).value = None
wb.save(common.WB_PATH)

def scan(posts):
    BOARD["posts"] = posts
    CALLS.clear()
    tr = common.Tracker()
    found = watcher.run(tr, interactive=False)
    tr.save()
    co = [v for k, v in watcher.load_state()["co"].items() if k.startswith("Workday")][0]
    walk = [c for c in CALLS if not c["searchText"]]
    return sorted(r["title"] for r in found), co, len(walk)

def age_state(days):
    st = watcher.load_state()
    for v in st["co"].values():
        v["order_checked"] = (TODAY - dt.timedelta(days=days)).isoformat()
        v["kw_pass"] = TODAY.isoformat()  # not the weekly keyword pass
    watcher.save_state(st)

found, co, pages = scan(SPLIT)
check("first scan after the update: the monthly check runs", (co.get("unsorted"), co.get("order_checked")),
      (True, TODAY.isoformat()))
check("...and list 2's Mechanical Engineer jobs are found", found.count("Mechanical Engineer") > 0, True)
age_state(1)
found, co, pages = scan(SPLIT)
check("a board not in date order is read to the end every scan", pages, 7)
BOARD["posts"] = SORTED
age_state(31)
found, co, pages = scan(SORTED)
check("monthly check finds it sorted again: forgotten", co.get("unsorted"), False)
age_state(1)
found, co, pages = scan(SORTED)
check("then a normal read, stopping at the window", pages, 4)

# --- Apple: 20 rows a page, but one job listed for several teams is one job, so pages read as 13
APPLE = [[{"id": f"{pg}-{i}", "title": "Product Design Engineer", "location": "Cupertino, CA",
           "link": f"https://jobs.apple.com/en-us/details/{pg}-{i}/x", "posted": TODAY - dt.timedelta(days=pg // 2)}
          for i in range(13)] for pg in range(10)]
SITE = []
class R:
    def __init__(self, t): self.text = t
def fake_site_get(url, params):
    SITE.append(params)
    pg = params["page"] - 1
    return R(json.dumps(pg if not params["search"] and pg < len(APPLE) else -1))
scanner.net.site_get = fake_site_get
scanner.sites.apple.parse_apple = lambda text: [dict(j, posted=dt.date.fromisoformat(j["posted"])) for j in
                                    json.loads(json.dumps(APPLE[int(text)] if int(text) >= 0 else [], default=str))]
watcher.CTX.window_days, watcher.CTX.walk_only = 3, True
watcher.CTX.d = {"note": {}, "board": {}, "walk": {}, "order": {}}
got = scanner.sites.apple.fetch_apple({}, ["engineer"])
want = sum(1 for pg in range(10) for _ in APPLE[pg] if pg // 2 <= 3)
check("Apple: a page of 13 isn't the last page", len([j for j in got if (TODAY - j["posted"]).days <= 3]), want)
check("Apple: stops at the first page entirely older than the window", watcher.WALK_INFO["Apple"], 9)
check("Apple: read reached the window, so no keyword searches on a daily scan", [p for p in SITE if p["search"]], [])
print("ALL PASS" if ok else "SOME FAILED")
