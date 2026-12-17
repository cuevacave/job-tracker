"""Roadmap item 1 on My Job Board: the Short window badge and "Closes ..." on New matches and My list, short-window
jobs on top, Due soonest on both, and the red highlight for 3 or fewer days left."""
import sys, os, threading, datetime as dt
APP = sys.argv[1]; sys.path.insert(0, APP); os.chdir(APP)
SHOTS = os.environ.get("JT_SHOTS") or __import__("tempfile").gettempdir()  # screenshots go here
import common, review
from http.server import HTTPServer
from playwright.sync_api import sync_playwright

ok = True
def check(label, got, want):
    global ok
    good = got == want
    ok &= good
    print(("PASS " if good else "FAIL ") + label + (f": {got}" if good else f": got {got}, want {want}"))

T = dt.date.today()
D = lambda n: dt.datetime.combine(T + dt.timedelta(days=n), dt.time())

# My list: a top pick, a plain job, a short-window job and one with a far deadline
tr = common.Tracker()
for j in [{"company": "StarCo", "title": "Top Pick Engineer", "notes": "\u2605", "fit_score": 6, "posted": D(-1)},
          {"company": "PlainCo", "title": "Plain Engineer", "fit_score": 9, "posted": D(-1)},
          {"company": "ShortCo", "title": "Short Window Engineer", "fit_score": 2, "posted": D(-2), "deadline": D(2)},
          {"company": "FarCo", "title": "Far Deadline Engineer", "fit_score": 4, "posted": D(-5), "deadline": D(20)}]:
    tr.add({**j, "location": "Pittsburgh, PA", "link": f"https://example.com/saved/{j['company']}", "status": "Saved",
            "applied": "No"})
tr.save()

# New matches: the newest-found job, a short-window job found yesterday, and one with a far deadline
s, rules, _ = review.view()
ROWS = [{"key": "n", "company": "NewestCo", "title": "Newest Engineer", "found": D(0), "posted": D(0)},
        {"key": "s", "company": "MedCo", "title": "Closing Soon Engineer", "found": D(-1), "posted": D(-2), "deadline": D(1)},
        {"key": "f", "company": "LaterCo", "title": "Later Deadline Engineer", "found": D(-2), "posted": D(-10), "deadline": D(9)}]
for r in ROWS:
    r.update(location="Denver, CO", loc_tier=2, link=f"https://example.com/post/{r['key']}", fit=5, years=1,
             track="Engineering", action=None, filtered=None)
real_view = review.view
review.view = lambda: (s, rules, ROWS)
srv = HTTPServer(("127.0.0.1", 8793), review.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1100, "height": 900})
    pg.goto("http://127.0.0.1:8793/"); pg.wait_for_selector(".card[data-i]")
    cos = lambda: pg.locator(".card[data-i] .co").all_inner_texts()
    check("short window on top, even in Newest found", cos(), ["MedCo", "NewestCo", "LaterCo"])
    first = pg.locator(".card[data-i]").first
    check("badge", first.locator(".g.sw").inner_text(), "Short window")
    check("closes text", first.locator(".dl").inner_text(), f"Closes {D(1):%b} {D(1).day} (1 day)")
    check("red when 3 or fewer days", "soon" in first.locator(".dl").get_attribute("class"), True)
    later = pg.locator(".card[data-i]").nth(2)
    check("no badge for a long window", later.locator(".g.sw").count(), 0)
    check("not red with 9 days left", "soon" in later.locator(".dl").get_attribute("class"), False)
    pg.screenshot(path=os.path.join(SHOTS, "short_window_new_matches.png"))
    if pg.locator("#fbox").get_attribute("open") is None:
        pg.click("#fbox > summary")
    pg.click('#fbox [data-s="due"]'); pg.wait_for_timeout(600)
    check("Due soonest", cos(), ["MedCo", "LaterCo", "NewestCo"])
    check("order named in the summary", "due soonest" in pg.locator("#fbox > summary").inner_text(), True)

    review.view = real_view
    pg.click('.tabs button[data-t="list"]'); pg.wait_for_selector("#list [data-id]")
    pg.click('[data-all="1"]'); pg.wait_for_timeout(600)
    names = lambda: [t.split("\n")[0] for t in pg.locator("#list tbody tr td:nth-child(2)").all_inner_texts()]
    check("apply order: short window, then top pick, then Fit", names(), ["ShortCo", "StarCo", "PlainCo", "FarCo"])
    row = pg.locator("#list tbody tr").first
    check("badge on My list", row.locator(".g.sw").inner_text(), "Short window")
    check("closes on My list", row.locator(".dl.soon").count(), 1)
    pg.screenshot(path=os.path.join(SHOTS, "short_window_my_list.png"))
    pg.click('[data-ls="due"]'); pg.wait_for_timeout(600)
    check("My list Due soonest", names(), ["ShortCo", "FarCo", "StarCo", "PlainCo"])
    check("Deadline column header", pg.locator("#list thead th").nth(5).inner_text(), "Deadline")
    pg.screenshot(path=os.path.join(SHOTS, "short_window_due_soonest.png"))
    b.close()
srv.shutdown()
print("ALL PASS" if ok else "SOME FAILED")
