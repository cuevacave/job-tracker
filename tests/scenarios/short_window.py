"""Roadmap item 1, without the board: reading deadlines, short windows, the apply order, the New Matches column and
the scan's notification."""
import sys, os, datetime as dt
APP = sys.argv[1]; sys.path.insert(0, APP); os.chdir(APP)
import openpyxl
import common, perks, apply, watcher, sheets, auto_scan
import scanner.postings

ok = True
def check(label, got, want):
    global ok
    good = got == want
    ok &= good
    print(("PASS " if good else "FAIL ") + label + (f": {got}" if good else f": got {got}, want {want}"))

T = dt.date.today()
D = lambda n: T + dt.timedelta(days=n)

# --- reading the deadline
check("Medtronic wording (was read as Jan 20)",
      perks.find_deadline("We anticipate the application window for this opening will close on - 2 Jan 2027"),
      dt.date(2027, 1, 2))
check("month day, year", perks.find_deadline("Applications accepted through December 18, 2026."), dt.date(2026, 12, 18))
check("closing date m/d/y", perks.find_deadline("Closing date: 3/5/2027"), dt.date(2027, 3, 5))
check("open until filled = none", perks.find_deadline("This position is open until filled."), None)
check("no deadline", perks.find_deadline("We offer great benefits and a 401k match."), None)
woodward = "Application window is anticipated to close 7 days from original posting date."
check("Woodward: 7 days from posting", perks.find_deadline(woodward, dt.date(2026, 12, 10)), dt.date(2026, 12, 17))
check("Woodward without a posted date", perks.find_deadline(woodward), None)
check("Woodward is a short window", apply.short_window(D(-2), perks.find_deadline(woodward, D(-2)), 7), True)
check("remain open until filled is not relative",
      perks.find_deadline("Application window will remain open until qualified candidates have been identified.", D(-2)), None)
check("perks.rules agrees", perks.rules("Apply by Jan 5 2027.").get("deadline", (None,))[0], dt.date(2027, 1, 5))
watcher.SITE_DEADLINES["https://x/site"] = "2027-02-01"
check("the site's own closing date wins", watcher.deadline_of("https://x/site", "Apply by Jan 5 2027.", dt.date(2026, 12, 1)),
      dt.date(2027, 2, 1))
check("a date before posting is ignored", watcher.deadline_of("https://x/none", "Apply by Jan 5 2026.", dt.date(2026, 6, 1)), None)

# --- short window
check("3 days after posting", apply.short_window(D(-1), D(2), 7), True)
check("exactly 7 days", apply.short_window(D(-5), D(2), 7), True)
check("8 days is not short", apply.short_window(D(-6), D(2), 7), False)
check("passed deadline is not short", apply.short_window(D(-3), D(-1), 7), False)
check("no posted date", apply.short_window(None, D(2), 7), False)
check("0 = off", apply.short_window(D(-1), D(2), 0), False)

# --- the apply order (My list / To Apply / jobs.csv Apply Rank)
rules = apply.ApplyRules({"watch_short_window": 7}, [])
jobs = [
    {"id": 1, "company": "Plain", "fit_score": 9, "posted": D(-1)},
    {"id": 2, "company": "Star", "fit_score": 3, "posted": D(-1), "notes": "\u2605"},
    {"id": 3, "company": "ShortLater", "fit_score": 1, "posted": D(-2), "deadline": D(4)},
    {"id": 4, "company": "ShortSoon", "fit_score": 1, "posted": D(-2), "deadline": D(1)},
    {"id": 5, "company": "ShortHasResume", "fit_score": 2, "posted": D(-2), "deadline": D(1), "resume": "BC_123"},
    {"id": 6, "company": "LongDeadline", "fit_score": 8, "posted": D(-2), "deadline": D(30)},
    {"id": 7, "company": "ShortStar", "fit_score": 1, "posted": D(-2), "deadline": D(3), "notes": "\u2605 great"},
]
check("apply order", [j["company"] for j in sorted(jobs, key=rules.job_key)],
      ["ShortSoon", "ShortStar", "ShortLater", "Star", "Plain", "LongDeadline", "ShortHasResume"])
check("setting 0 turns it off", [j["company"] for j in sorted(jobs, key=apply.ApplyRules({"watch_short_window": 0}, []).job_key)][:2],
      ["Star", "ShortStar"])

# --- New Matches: the Deadline column, upgrading an older sheet, short-window rows on top
tr = common.Tracker()
wb = tr.wb
old_head = [h for h in sheets.NM_HEAD if h != "Deadline"]
ws = wb["New Matches"]
for c in range(1, ws.max_column + 1):
    ws.cell(1, c).value = None
for i, h in enumerate(old_head, 1):
    ws.cell(1, i).value = h
ws.cell(2, old_head.index("Company") + 1).value = "OldRowCo"
ws.cell(2, old_head.index("Title") + 1).value = "Engineer"
ws.cell(2, old_head.index("Link") + 1).value = "https://example.com/old"
sheets.build_watch_sheets(wb)
head = [str(c.value or "") for c in wb["New Matches"][1]][:len(sheets.NM_HEAD)]
check("older sheet gets the Deadline column", "Deadline" in head and head == sheets.NM_HEAD, True)
check("older sheet keeps its rows", [r["company"] for r in sheets.read_new_matches(wb)], ["OldRowCo"])
rows = [{"key": "a", "company": "Normal", "title": "Engineer A", "link": "https://e/a", "found": T, "posted": D(-1), "fit": 9},
        {"key": "b", "company": "Short", "title": "Engineer B", "link": "https://e/b", "found": T, "posted": D(-1),
         "deadline": D(3), "fit": 1}]
watcher.fill_columns(tr, rows)
check("short-window row on top of New Matches", [r["company"] for r in sorted(rows, key=watcher.nm_order)], ["Short", "Normal"])
sheets.write_new_matches(wb, rows)
back = {r["company"]: r for r in sheets.read_new_matches(wb)}
dl = back["Short"]["deadline"]
check("deadline saved and read back", (dl.date() if isinstance(dl, dt.datetime) else dl), D(3))

# --- the scan reads the deadline for each new match
scanner.postings.fetch_descriptions = lambda cands: {c["pj"]["link"]: "Responsibilities: design parts. " * 10 +
                                            f"Applications accepted through {D(2):%B %d, %Y}." for c in cands}
cand = {"pj": {"link": "https://e/c", "title": "Design Engineer"},
        "row": {"company": "Medtronic", "title": "Design Engineer", "found": T, "posted": D(-1)}}
watcher.check_requirements([cand], tr.s)
check("scan saves the deadline", cand["row"].get("deadline"), D(2))

# --- the notification
s = dict(tr.s, watch_short_window=7)
found = [{"company": "Medtronic", "title": "Program Manager", "posted": D(-2), "deadline": D(1), "filtered": None},
         {"company": "Other", "title": "Engineer", "posted": D(-2), "deadline": D(3), "filtered": None},
         {"company": "Filtered", "title": "Engineer", "posted": D(-2), "deadline": D(0), "filtered": "years: 5+"},
         {"company": "NoDeadline", "title": "Engineer", "posted": D(-2), "filtered": None}]
note = watcher.short_window_note(found, s)
check("notification text", note, f"Short window: Medtronic - Program Manager, closes {D(1):%b %d} (+1 more). See New Matches.")
sent = []
auto_scan.notify = lambda msg, title="": sent.append((title, msg))
auto_scan.notify_short(found, s)
check("notification sent", sent, [("Job Tracker: closes soon", note)])
sent.clear()
auto_scan.notify_short([r for r in found if r["company"] in ("Filtered", "NoDeadline")], s)
check("no notification for filtered or no-deadline jobs", sent, [])

# --- jobs.csv columns are unchanged
check("jobs.csv columns unchanged", "deadline" in common.Tracker.CSV_KEYS and "apply_rank" in common.Tracker.CSV_KEYS, True)

print("ALL PASS" if ok else "SOME FAILED")
