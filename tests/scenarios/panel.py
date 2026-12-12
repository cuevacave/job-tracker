"""The simpler filter panel: one Order row (Newest / My order / Fewest years) that keeps filters, Tier 1-2, Clear
filters, More filters, Track chips."""
import sys, os, threading, datetime as dt
APP = sys.argv[1]; sys.path.insert(0, APP); os.chdir(APP)
SHOTS = os.environ.get("JT_SHOTS") or __import__("tempfile").gettempdir()  # screenshots go here
import review
from http.server import HTTPServer
from playwright.sync_api import sync_playwright

s, rules, _ = review.view()
today = dt.datetime.combine(dt.date.today(), dt.time())
spec = [  # title, years, tier, track, days ago found
    ("Design Engineer A", 3, 2, "Engineering", 0), ("Test Engineer B", None, 1, "Engineering", 1),
    ("Sales Engineer C", 0, 2, "Other engineering / adjacent", 2), ("Program Manager 1 D", 1, 4, "PM / Customer", 0),
    ("Quality Engineer E", 2, 3, "Engineering", 3), ("Supplier Engineer F", 0, 1, "Engineering", 4),
]
ROWS = [{"key": f"k{i}", "company": f"Co{i}", "title": t, "location": "Denver, CO", "loc_tier": tier, "found": today - dt.timedelta(days=d),
         "posted": today - dt.timedelta(days=d), "link": f"https://example.com/{i}", "fit": 5, "years": y, "track": tr,
         "action": None, "filtered": None} for i, (t, y, tier, tr, d) in enumerate(spec)]
review.view = lambda: (s, rules, ROWS)
srv = HTTPServer(("127.0.0.1", 8797), review.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
ok = True
def check(label, got, want):
    global ok
    good = got == want
    ok &= good
    print(("PASS " if good else "FAIL ") + label + (f": {got}" if good else f": got {got}, want {want}"))

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1100, "height": 1000})
    pg.goto("http://127.0.0.1:8797/"); pg.wait_for_selector(".card[data-i]")
    titles = lambda: [t.split(" ")[-1] for t in pg.locator(".card[data-i] .ti").all_inner_texts()]
    rows = lambda: pg.locator("#fbox > .frow > b").all_inner_texts()
    check("rows shown", rows(), ["Order", "Tier", "Years", "Posted", "Role", "Track", "Search"])
    check("no Views or Sort row", any(r in ("Views", "Sort") for r in rows()), False)
    check("More filters folded", pg.locator("#fmore").get_attribute("open"), None)
    check("newest first (default)", titles(), ["A", "D", "B", "C", "E"])
    pg.click('#fbox [data-s="years"]'); pg.wait_for_timeout(600)
    check("fewest years first", titles(), ["C", "F", "D", "E", "A"])
    pg.click("#ft12"); pg.wait_for_timeout(600)
    check("Tier 1-2 keeps the order", titles(), ["C", "F", "A", "B"])
    pg.click('#fbox [data-f="track"][data-v="adj"]'); pg.wait_for_timeout(600)
    check("Track: adjacent (old 'PM / Customer' counts too)", titles(), ["C"])
    pg.click("#fclear"); pg.wait_for_timeout(600)
    check("Clear filters keeps the order", titles(), ["C", "F", "D", "E", "A"])
    pg.click('#fbox [data-f="track"][data-v="adj"]'); pg.wait_for_timeout(600)
    check("adjacent, all tiers", titles(), ["C", "D"])
    pg.click('#fbox [data-s="mine"]'); pg.wait_for_timeout(600)
    check("My order keeps the Track filter", sorted(titles()), ["C", "D"])
    pg.click("#fmore summary"); pg.wait_for_timeout(300)
    check("More filters rows", pg.locator("#fmore .frow > b").all_inner_texts(), ["Found", "Priority", "Group", "Pay"])
    pg.click("#fclear"); pg.click('#fbox [data-s="new"]'); pg.wait_for_timeout(600)
    pg.screenshot(path=os.path.join(SHOTS, "panel.png"))
    b.close()
srv.shutdown()
print("ALL PASS" if ok else "SOME FAILED")
