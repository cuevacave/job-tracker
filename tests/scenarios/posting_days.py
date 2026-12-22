"""Roadmap item 7: the record of when postings leave a company's site (posting_days.py)."""
import sys, os, json, hashlib, builtins, datetime as dt
APP = sys.argv[1]; sys.path.insert(0, APP); os.chdir(APP)
import common, linkcheck, posting_days as P, review, watcher
import scanner.postings
import scanner.sites.workday

ok = True
def check(label, got, want):
    global ok
    good = got == want
    ok &= good
    print(("PASS " if good else "FAIL ") + label + (f": {got}" if good else f": got {got}, want {want}"))

T = dt.date.today()
D = lambda n: T + dt.timedelta(days=n)
post = lambda i, day, **k: {"id": i, "title": f"Engineer {i}", "location": "", "link": f"https://example.com/{i}", "posted": day, **k}
many = [post(f"k{i}", D(-1)) for i in range(8)]  # postings that stay up, so one closing isn't "most of the board"

# --- whole-board sites: a posting that's gone on two days has closed
F = 'Greenhouse:{"x": 1}'
rec = P.empty()
P.saw(rec, F, "BigCo", many + [post("a", D(0)), post("old", D(-90))], True, D(0))
P.saw(rec, F, "BigCo", many, True, D(1)); P.saw(rec, F, "BigCo", many, True, D(1))
e = rec["p"][F]
check("two misses on one day: not closed", (e["a"].get("m"), e["a"].get("c")), (D(1).isoformat(), None))
P.saw(rec, F, "BigCo", many + [post("old", D(-90))], True, D(2))
check("missing on a second day: closed, on the first one", (e["a"].get("c"), e["a"]["m"]), (1, D(1).isoformat()))
check("came back: open again", (e["old"].get("m"), e["old"].get("c"), e["old"]["s"]), (None, None, D(2).isoformat()))

# --- sites read newest-first or by search: missing from the list proves nothing, the job's own link decides
W = 'Workday:{"x": 1}'
rec = P.empty()
P.saw(rec, W, "BigCo", many + [post("a", D(0))], False, D(0))
P.saw(rec, W, "BigCo", many, False, D(1)); P.saw(rec, W, "BigCo", many, False, D(2))
e = rec["p"][W]
check("out of view: not closed, not even missing", (e["a"].get("c"), e["a"].get("m"), e["a"]["s"]), (None, None, D(0).isoformat()))
P.link_results(rec, {"https://example.com/a": "closed", "https://example.com/k0": "unknown"}, today=D(1))
check("link looked closed once: not closed yet", (e["a"].get("c"), e["a"].get("m"), e["k0"].get("m")), (None, D(1).isoformat(), None))
P.link_results(rec, {"https://example.com/a": "closed"}, today=D(2))
check("and again on another day: closed", (e["a"].get("c"), e["a"]["m"]), (1, D(1).isoformat()))
P.saw(rec, W, "BigCo", many + [post("a", D(0))], False, D(3))
check("back in a scan: open", (e["a"].get("c"), e["a"].get("m")), (None, None))
P.link_results(rec, {"https://example.com/elsewhere": "closed"}, {"https://example.com/elsewhere": W + "|k1"}, today=D(3))
check("older jobs are matched by their key", e["k1"].get("m"), D(3).isoformat())

# --- reads that prove nothing
for label, posts, whole in (("partial read", many, False), ("empty read", [], True),
                          ("most of the board gone at once", many[:2], True)):
    rec = P.empty()
    P.saw(rec, F, "BigCo", many + [post("a", D(0))], True, D(0))
    P.saw(rec, F, "BigCo", posts, whole, D(1)); P.saw(rec, F, "BigCo", posts, whole, D(2))
    check(f"{label}: nothing closed", [i for i, e in rec["p"][F].items() if e.get("m")], [])

# --- a board without dates uses the day a posting first showed up
rec = P.empty()
nodate = [post(f"n{i}", None) for i in range(6)]
P.saw(rec, 'JazzHR:{}', "NoDates", nodate, True, D(0))
P.saw(rec, 'JazzHR:{}', "NoDates", nodate + [post("new", None)], True, D(1))
check("no dates: new since the last read = posted that day", (rec["p"]['JazzHR:{}']["n0"].get("p"), rec["p"]['JazzHR:{}']["new"].get("p")),
      (None, D(1).isoformat()))

# --- the typical-days math, with a known answer: 10 postings; 3 close at 2 days, 3 at 10, 4 still open at 20
def entry(p, days, closed):
    e = {"p": p.isoformat(), "f": p.isoformat(), "s": (p + dt.timedelta(days=days)).isoformat()}
    if closed:
        e.update(m=e["s"], c=1)
    return e
rec = P.empty(); rec["co"][F] = {"name": "FastCo"}
rec["p"][F] = {str(i): entry(D(-20), d, c) for i, (d, c) in enumerate([(2, 1)] * 3 + [(10, 1)] * 3 + [(20, 0)] * 4)}
s = P.summary(rec, 7)["FastCo"]
check("half closed by day 10; 30% within 7 days", (s["days"], s["more"], s["fast"], s["watched"], s["closed"], s["enough"]),
      (10, False, 0.3, 10, 6, True))
rec["p"][F] = {str(i): entry(D(-20), d, c) for i, (d, c) in enumerate([(5, 1)] * 3 + [(20, 0)] * 9)}
s = P.summary(rec, 7)["FastCo"]
check("most still open: 'more than'", (s["days"], s["more"], s["fast"]), (20, True, 0.25))
rec["p"][F]["late"] = {**entry(D(-60), 61, 1), "f": D(-10).isoformat()}
check("first seen long after it was posted: not counted", P.summary(rec, 7)["FastCo"]["closed"], 3)
rec["p"][F] = {str(i): entry(D(-20), 2, 1) for i in range(5)}
check("5 postings: not enough data", P.summary(rec, 7)["FastCo"]["enough"], False)

# --- what a card shows
st = {"FastCo": {"days": 10, "more": False, "fast": 0.3, "watched": 10, "closed": 6, "rough": False, "enough": True},
      "SlowCo": {"days": 30, "more": True, "fast": 0.1, "watched": 20, "closed": 4, "rough": False, "enough": True},
      "NewCo": {"days": 2, "more": False, "fast": 1.0, "watched": 2, "closed": 2, "rough": False, "enough": False}}
fast = lambda *a: bool(P.for_job(st, *a)["fast"])
check("badge: new job, no deadline", fast("FastCo", D(-2), None, 7), True)
check("no badge: has a deadline", fast("FastCo", D(-2), D(3), 7), False)
check("no badge: posted over 7 days ago", fast("FastCo", D(-8), None, 7), False)
check("no badge: setting 0", fast("FastCo", D(-2), None, 0), False)
check("no badge: company isn't fast", fast("SlowCo", D(-2), None, 7), False)
check("not enough data: no badge, no line", P.for_job(st, "NewCo", D(-2), None, 7), {"open_days": None, "open_more": False, "fast": None})

# --- a real scan (fake site): the same jobs are found with and without the record, and the record fills up
def fake(sysname):
    def f(params, search):
        tag = hashlib.md5(json.dumps(params, sort_keys=True).encode()).hexdigest()[:6]
        return [{"id": f"{tag}-{i}", "title": f"Mechanical Engineer {i:02}", "location": "Pittsburgh, PA",
                 "link": f"https://example.com/{tag}/{i}", "posted": T - dt.timedelta(days=i)} for i in range(20)]
    return f
for k in list(watcher.FETCH):
    watcher.FETCH[k] = fake(k)
scanner.postings.fetch_descriptions = lambda cands: {}
scanner.sites.workday.workday_location = lambda pj: pj["location"]
builtins.input = lambda *a: ""
def broken(*a, **k):
    raise RuntimeError("broken")
real = P.saw, P.save, P.ensure_seeded
P.saw = P.save = P.ensure_seeded = broken
found = lambda: sorted(r["key"] for r in watcher.run(common.Tracker(), interactive=False))
without = found()
check("a broken record never stops a scan", len(without) > 0, True)
P.saw, P.save, P.ensure_seeded = real
watcher.STATE_PATH.unlink()
check("same jobs found with the record", found() == without, True)
rec = P.load()
n = sum(len(v) for v in rec["p"].values())
check("the scan wrote down every posting", (n > 0, n % 20, bool(rec.get("seeded"))), (True, 0, True))

# --- the daily link check: recent jobs the scan didn't see; changes the record, never the workbook or state.json
feed = next(iter(rec["p"]))
for e in rec["p"][feed].values():
    e["s"] = D(-1).isoformat()
rec["p"]['Google:{}'] = {"g": {**entry(D(-1), 0, 0), "l": "https://example.com/google"}}
P.save(rec)
ws = watcher.load_state(); key = sorted(k for k in without if k.startswith(feed + "|"))[0]
ws["seen"] = {k: T.isoformat() for k in without + ["Google:{}|g"]}; watcher.save_state(ws)
asked = []
linkcheck.check_many = lambda links: asked.extend(links) or {l: "closed" if l.endswith("/3") else "open" for l in links}
files = [common.WB_PATH, common.STATE_PATH, watcher.STATE_PATH]
before = [f.read_bytes() if f.exists() else None for f in files]
P.check_recent()
check("asks only about recent jobs of the company not seen today", (len(asked), "https://example.com/google" in asked), (P.RECENT_DAYS + 1, False))
check("nothing else changed", [f.read_bytes() if f.exists() else None for f in files] == before, True)
got = P.load()["p"][feed]
check("looked closed once: missing, not closed", [(i.split("-")[1], e.get("c")) for i, e in got.items() if e.get("m")], [("3", None)])
check("once a day", P.check_recent(), 0)

# --- the first fill, from jobs you've been shown and the weekly link checks
rows = [{"key": F + "|1", "company": "SeedCo", "posted": D(-30), "found": D(-29), "link": "https://example.com/s1"},
        {"key": F + "|2", "company": "SeedCo", "posted": D(-30), "found": D(-29), "link": "https://example.com/s2"},
        {"key": F + "|3", "company": "SeedCo", "posted": None, "found": D(-29), "link": "https://example.com/s3"},
        {"key": "Eightfold:{}|4", "company": "EightCo", "posted": D(-30), "found": D(-29), "link": "https://example.com/s4"}]
rec = P.empty()
P.seed(rec, rows, {}, {"link_seen": {"https://example.com/s1": ["gone", D(-3).isoformat()], "https://example.com/s2": ["open", D(-3).isoformat()],
                                      "https://example.com/s4": ["open", D(-3).isoformat()]}, "closing": {}})
e = rec["p"][F]
check("closed job: closed about a week before it was confirmed", (e["1"]["c"], e["1"]["m"], e["1"]["r"]), (1, D(-10).isoformat(), 1))
check("open job: open on its last check; no posted date: left out", (e["2"]["s"], "3" in e), (D(-3).isoformat(), False))
check("Eightfold links can't tell", rec["p"]["Eightfold:{}"]["4"]["s"], D(-29).isoformat())
print("ALL PASS" if ok else "SOME FAILED")
