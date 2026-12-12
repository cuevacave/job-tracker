"""#64 on the board: the note after clearing, See them -> Skipped with Cleared on, the Show filter, Settings numbers."""
import sys, os, json, threading, datetime as dt
APP = sys.argv[1]; sys.path.insert(0, APP); os.chdir(APP)
SHOTS = os.environ.get("JT_SHOTS") or __import__("tempfile").gettempdir()  # screenshots go here
import review
from http.server import HTTPServer
from playwright.sync_api import sync_playwright

st = json.loads(review.CLEARED.read_text())
st["log"] = [{"stamp": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "n": 3}]
review.CLEARED.write_text(json.dumps(st))
srv = HTTPServer(("127.0.0.1", 8798), review.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
ok = True
def check(label, got, want):
    global ok
    good = got == want
    ok &= good
    print(("PASS " if good else "FAIL ") + label + (f": {got}" if good else f": got {got}, want {want}"))

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1100, "height": 900})
    pg.goto("http://127.0.0.1:8798/"); pg.wait_for_timeout(1200)
    note = pg.locator("#cnote")
    check("note shown", note.count() == 1 and "3 jobs you hadn't decided on moved to Skipped" in note.inner_text(), True)
    pg.screenshot(path=os.path.join(SHOTS, "clear_note.png"))
    pg.click("#cseen"); pg.wait_for_timeout(900)
    check("Skipped tab on", pg.locator('.tabs button[data-t="skipped"]').get_attribute("class") or "", "on")
    check("Cleared chip on", pg.locator('#sbox [data-why="cleared"]').get_attribute("class"), "fc on")
    reasons = pg.locator(".card[data-i] .grey").all_inner_texts()
    check("only cleared jobs", bool(reasons) and all("No decision after" in r for r in reasons), True)
    pg.screenshot(path=os.path.join(SHOTS, "clear_skipped.png"))
    pg.click('#sbox [data-why=""]'); pg.wait_for_timeout(700)
    n_all = pg.locator(".card[data-i]").count()
    pg.click('#sbox [data-why="me"]'); pg.wait_for_timeout(700)
    mine = pg.locator(".card[data-i] .grey").all_inner_texts()
    check("Skipped by me excludes cleared", all("No decision after" not in r for r in mine), True)
    pg.fill("#sq", "after 30"); pg.wait_for_timeout(900)
    pg.click('#sbox [data-why=""]'); pg.wait_for_timeout(700)
    check("search by reason", [t.split(":")[-1].strip() for t in pg.locator(".card[data-i] .grey").all_inner_texts()],
          ["No decision after 30 days"])
    print("  All:", n_all, "cards")
    pg.goto("http://127.0.0.1:8798/"); pg.wait_for_timeout(1000)
    check("note gone after See them", pg.locator("#cnote").count(), 0)
    pg.click('.tabs button[data-t="settings"]'); pg.wait_for_timeout(800)
    check("settings show 0 / 0", (pg.input_value("#s_cfar"), pg.input_value("#s_cdays")), ("0", "0"))
    pg.fill("#s_cfar", "7"); pg.fill("#s_cdays", ""); pg.click("#s_save"); pg.wait_for_timeout(700)
    pend = review.load_pending()["settings"]
    check("saved: 7, blank = default", (pend.get("review_clear_far"), pend.get("review_clear_days")), (7, None))
    pg.screenshot(path=os.path.join(SHOTS, "clear_settings.png"), full_page=True)
    b.close()
srv.shutdown()
print("ALL PASS" if ok else "SOME FAILED")
