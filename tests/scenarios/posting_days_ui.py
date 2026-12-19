"""Roadmap item 7 on My Job Board: "Usually open ...", "Often closes fast" and Settings > How long postings stay open."""
import sys, os, threading, datetime as dt
APP = sys.argv[1]; sys.path.insert(0, APP); os.chdir(APP)
SHOTS = os.environ.get("JT_SHOTS") or __import__("tempfile").gettempdir()
import common, posting_days as P, review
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
tr = common.Tracker()
import sheets, watcher
A, B, C = [w["company"] for w in sheets.read_watchlist(tr.wb) if watcher.is_active(w)][:3]
for co, title in ((A, "Saved Fast Engineer"), (C, "Saved Unknown Engineer")):
    tr.add({"company": co, "title": title, "fit_score": 5, "posted": D(-1), "location": "Pittsburgh, PA",
            "link": f"https://example.com/saved/{title[6:10]}", "status": "Saved", "applied": "No"})
tr.save()

def entry(days, closed):
    p = T - dt.timedelta(days=30)
    e = {"p": p.isoformat(), "f": p.isoformat(), "s": (p + dt.timedelta(days=days)).isoformat()}
    return {**e, "m": e["s"], "c": 1} if closed else e
rec = P.empty(); rec["seeded"] = T.isoformat()
for feed, name, obs in (("a", A, [(4, 1)] * 5 + [(9, 1)] * 4 + [(30, 0)] * 3), ("b", B, [(12, 1)] * 3 + [(30, 0)] * 17),
                        ("c", C, [(2, 1)] * 2)):
    rec["co"][feed] = {"name": name, "read": None}
    rec["p"][feed] = {str(i): entry(*o) for i, o in enumerate(obs)}
P.save(rec)

s, rules, _ = review.view()
ROWS = [{"key": "1", "company": B, "title": "Slow Engineer", "found": D(0), "posted": D(0)},
        {"key": "2", "company": A, "title": "Fast Engineer", "found": D(-1), "posted": D(-1)},
        {"key": "3", "company": A, "title": "Fast Engineer With Date", "found": D(-2), "posted": D(-2), "deadline": D(20)},
        {"key": "4", "company": C, "title": "Unknown Engineer", "found": D(-3), "posted": D(-3)}]
for r in ROWS:
    r.update(location="Denver, CO", loc_tier=2, link=f"https://example.com/post/{r['key']}", fit=5, years=1,
             track="Engineering", action=None, filtered=None)
real_view = review.view
review.view = lambda: (s, rules, ROWS)
srv = HTTPServer(("127.0.0.1", 8794), review.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1100, "height": 900})
    errors = []; pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto("http://127.0.0.1:8794/"); pg.wait_for_selector(".card[data-i]")
    card = lambda i: pg.locator(".card[data-i]").nth(i)
    check("order unchanged: newest found first", pg.locator(".card[data-i] .ti").all_inner_texts(),
          ["Slow Engineer", "Fast Engineer", "Fast Engineer With Date", "Unknown Engineer"])
    check("badge only on the fast company's job without a deadline", [card(i).locator(".g.fast").count() for i in range(4)], [0, 1, 0, 0])
    check("line", [card(i).locator(".uo").all_inner_texts() for i in range(4)],
          [["Usually open more than 30 days"], ["Usually open about 9 days"], ["Usually open about 9 days"], []])
    check("the numbers on hover", "42% of this company's postings closed within 7 days (12 watched)" in card(1).locator(".g.fast").get_attribute("title"), True)
    pg.screenshot(path=os.path.join(SHOTS, "posting_days_new_matches.png"))
    review.view = real_view
    pg.click('.tabs button[data-t="list"]'); pg.wait_for_selector("#list [data-id]")
    pg.click('[data-all="1"]'); pg.wait_for_timeout(600)
    row = pg.locator("#list tbody tr", has_text="Saved Fast")
    check("My list: badge and line", (row.locator(".g.fast").count(), row.locator(".uo").inner_text()), (1, "Usually open about 9 days"))
    pg.screenshot(path=os.path.join(SHOTS, "posting_days_my_list.png"))
    pg.click('.tabs button[data-t="settings"]'); pg.wait_for_selector("#openbox table")
    check("Settings table, fastest first", [r.split("\t")[:3] for r in pg.locator("#openbox tbody tr").all_inner_texts()],
          [[A, "about 9 days", "42%"], [B, "more than 30 days", "0%"]])
    check("the rest: not enough data", f"{C} (2)" in pg.locator("#openbox details").inner_text() or pg.locator("#openbox details").text_content().find(f"{C} (2)") >= 0, True)
    pg.locator("#openbox").screenshot(path=os.path.join(SHOTS, "posting_days_settings.png"))
    check("no page errors", errors, [])
    b.close()
srv.shutdown()
print("ALL PASS" if ok else "SOME FAILED")
