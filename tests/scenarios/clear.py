"""#64: undecided New Matches go to Skipped through a real (fake-site) scan: limits, referral, unclear tier, new
location, pending decision, filtered, first-run safeguard, 30-day rule, Bring back with a fresh clock, settings 0."""
import sys, os, json, datetime as dt, builtins, csv
APP = sys.argv[1]; sys.path.insert(0, APP); os.chdir(APP)
import common, sheets, watcher, review, openpyxl
import scanner.postings

TODAY = dt.date.today()
day = lambda n: dt.datetime.combine(TODAY - dt.timedelta(days=n), dt.time())
for k in list(watcher.FETCH):
    watcher.FETCH[k] = lambda params, search: []
scanner.postings.fetch_descriptions = lambda cands: {}
builtins.input = lambda *a: ""
ok = True
def check(label, got, want):
    global ok
    good = got == want
    ok &= good
    print(("PASS " if good else "FAIL ") + label + (f": {got}" if good else f": got {got}, want {want}"))

def setting(label, value):
    wb = openpyxl.load_workbook(common.WB_PATH)
    for row in wb["Settings"].iter_rows(min_row=1, max_col=2):
        if row[0].value == label:
            row[1].value = value
    wb.save(common.WB_PATH)

def put_rows(rows):
    tr = common.Tracker(); tr.ensure_settings_rows()
    full = [{k: r.get(k) for k in sheets.NM_KEYS} for r in rows]
    sheets.write_new_matches(tr.wb, full, n_new=0); tr.save()

def scan():
    tr = common.Tracker()
    watcher.run(tr, interactive=False); tr.save()
    return {r["key"]: r for r in sheets.read_new_matches(openpyxl.load_workbook(common.WB_PATH))}

def row(key, company, title, tier, found, **kw):
    return {**dict(key=key, company=company, title=title, location="Somewhere, PA", loc_tier=tier, found=day(found),
                   posted=day(found + 1), link=f"https://example.com/{key}"), **kw}

for f in (review.DECISIONS, review.CLEARED, review.PENDING):
    if f.exists():
        f.unlink()
setting("Apply: referral companies", "RefCo")
# clearing has been on for 60 days
review.CLEARED.write_text(json.dumps({"since": (TODAY - dt.timedelta(days=60)).isoformat(), "log": []}))
put_rows([
    row("far6", "FarCo", "Design Engineer", 4, 6),            # Tier 4, 6 days: cleared (5)
    row("far5", "FarCo", "Test Engineer", 4, 5),              # Tier 4, 5 days: kept (after 5 days)
    row("ref10", "RefCo", "Design Engineer", 4, 10),          # referral, Tier 4, 10 days: kept (20)
    row("t2_21", "MidCo", "Quality Engineer", 2, 21),         # Tier 2, 21 days: cleared (20)
    row("t2_19", "MidCo", "Process Engineer", 2, 19),         # Tier 2, 19 days: kept
    row("u10", "WhereCo", "Systems Engineer", None, 10, location="Multiple Locations"),  # unclear: kept (20)
    row("multi_old", "TwoCo", "Mech Engineer", 4, 9),         # same card as a place found yesterday: kept
    row("multi_new", "TwoCo", "Mech Engineer", 2, 1),
    row("pend", "PendCo", "Design Engineer", 4, 12),          # decided on the board, not saved yet: kept
    row("grey", "GreyCo", "Design Engineer", 4, 12, filtered="too senior"),  # filtered: not logged
    row("added", "AddCo", "Design Engineer", 4, 12, action="Add"),           # decided in Excel: untouched
])
review.save_pending({"decisions": [{"key": "pend", "action": "Add", "reason": "", "star": False,
                                    "row": {"key": "pend", "company": "PendCo"}}], "settings": {}})
nm = scan()
check("cleared rows left New Matches", sorted(k for k in ("far6", "t2_21") if k not in nm), ["far6", "t2_21"])
check("kept rows still there", sorted(k for k in ("far5", "ref10", "t2_19", "u10", "multi_old", "multi_new", "pend") if k in nm),
      sorted(["far5", "ref10", "t2_19", "u10", "multi_old", "multi_new", "pend"]))
decs = review.read_decisions()
check("logged as Skip with reasons", sorted((d["Key"], d["Decision"], d["Reason"]) for d in decs),
      [("far6", "Skip", "No decision after 5 days"), ("t2_21", "Skip", "No decision after 20 days")])
review.save_pending({"decisions": [], "settings": {}})
_, cs, counts = review.cards("skipped", {"why": {"cleared"}})
check("Skipped tab, Cleared filter", sorted(g[0]["key"] for g in cs), ["far6", "t2_21"])
check("Why counts", counts["why"], {"cleared": 2})
_, cs, _ = review.cards("skipped", {"q": "no decision after 20"})
check("search by reason", [g[0]["key"] for g in cs], ["t2_21"])
check("note data", [x["n"] for x in review.recent_clears()], [2])

# Bring back far6: back on New Matches with today's date, and the next scan leaves it alone
review.decide({"action": "restore", "keys": ["far6"]})
print("  save:", review.apply_now().get("message", "")[:80])
nm = scan()
check("brought back, fresh clock", (nm.get("far6") or {}).get("found") and review._found(nm["far6"]) == TODAY, True)
check("cleared job not re-added by scan", "t2_21" in nm, False)
check("unclear place still kept after a second scan", ("u10" in nm, (nm.get("u10") or {}).get("loc_tier")), (True, None))

# first run on an existing board: nothing goes at once
review.CLEARED.unlink()
put_rows([row("old9", "OldCo", "Design Engineer", 4, 9), row("old35", "OldCo", "Quality Engineer", 2, 35)])
nm = scan()
check("first run keeps a 9-day Tier 4 job", "old9" in nm, True)
check("first run: 35-day job still goes, to Skipped", "old35" in nm, False)
check("since = today", json.loads(review.CLEARED.read_text())["since"], TODAY.isoformat())

# settings 0 = never (the 30-day rule still applies)
setting("Review: clear far jobs after (days)", 0)
setting("Review: clear other jobs after (days)", 0)
review.CLEARED.write_text(json.dumps({"since": (TODAY - dt.timedelta(days=60)).isoformat(), "log": []}))
put_rows([row("z10", "ZCo", "Design Engineer", 4, 10), row("z25", "ZCo", "Quality Engineer", 2, 25)])
nm = scan()
check("0 = never", sorted(k for k in ("z10", "z25") if k in nm), ["z10", "z25"])
print("ALL PASS" if ok else "SOME FAILED")
