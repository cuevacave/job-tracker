"""#65: Next 5 after deciding some cards must show the very next undecided cards (no skips); the end wraps to the top."""
import sys, os, threading, datetime as dt
APP = sys.argv[1]; sys.path.insert(0, APP); os.chdir(APP)
SHOTS = os.environ.get("JT_SHOTS") or __import__("tempfile").gettempdir()  # screenshots go here
import review
from http.server import HTTPServer
from playwright.sync_api import sync_playwright

s, rules, _ = review.view()
today = dt.datetime.combine(dt.date.today(), dt.time())
ROWS = [{"key": f"k{i:02}", "company": f"Co{i:02}", "title": f"Mechanical Engineer {i:02}", "location": "Denver, CO",
         "loc_tier": 2, "found": today, "posted": today - dt.timedelta(days=i), "link": f"https://example.com/{i}",
         "fit": 5, "years": 0, "action": None, "filtered": None} for i in range(1, 24)]
review.view = lambda: (s, rules, ROWS)
if os.path.exists(review.PENDING if hasattr(review, "PENDING") else "review_pending.json"):
    os.remove(review.PENDING if hasattr(review, "PENDING") else "review_pending.json")
srv = HTTPServer(("127.0.0.1", 8799), review.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()

ok = True
def check(label, got, want):
    global ok
    good = got == want
    ok &= good
    print(("PASS " if good else "FAIL ") + label + (f": {got}" if good else f": got {got}, want {want}"))

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    pg.goto("http://127.0.0.1:8799/"); pg.wait_for_selector(".card[data-i]")
    shown = lambda: [t[-2:] for t in pg.locator(".card[data-i]:not(.done) .ti").all_inner_texts()]
    nav = lambda: pg.locator("#nav span").inner_text()
    def key(k, wait=True):
        pg.keyboard.press(k); pg.wait_for_timeout(350)
    check("first page", shown(), ["01", "02", "03", "04", "05"])
    # decide 4 of 5 (A = add), leave 05, press Next: must show 06-10, not 10-14
    for _ in range(4):
        key("a")
    check("left on screen", shown(), ["05"])
    key("n")
    check("after Next with 4 decided", shown(), ["06", "07", "08", "09", "10"])
    check("nav", nav(), "2-6 of 19 left to review")
    key("p")
    check("Previous", shown(), ["05", "06", "07", "08", "09"])
    key("n")
    check("Next again (nothing decided)", shown(), ["10", "11", "12", "13", "14"])
    # all 5 decided: the next 5 slide in on their own
    for _ in range(5):
        key("a")
    pg.wait_for_timeout(500)
    check("all 5 decided -> next 5", shown(), ["15", "16", "17", "18", "19"])
    # decide 2, Later 1, Next: 20-23
    key("a"); key("a"); key("l")
    key("n")
    check("after 2 decided + 1 Later", shown(), ["20", "21", "22", "23", "17"])
    # decide everything left on the last page: wraps to the top with the passed-over jobs
    for _ in range(5):
        key("a")
    pg.wait_for_timeout(600)
    check("end wraps to the passed-over jobs", shown(), ["05", "06", "07", "08", "09"])
    check("wrap message shown", "end of the list" in pg.locator("#msg").inner_text(), True)
    pg.screenshot(path=os.path.join(SHOTS, "next5.png"), full_page=False)
    b.close()
srv.shutdown()
print("ALL PASS" if ok else "SOME FAILED")
