"""My Job Board: Scans section (automatic scan switch, Catch up with progress), long-break note, Open posting buttons,
My list's Not interested / Job closed buttons."""
import sys, os, json, threading, datetime as dt
APP = sys.argv[1]; sys.path.insert(0, APP); os.chdir(APP)
SHOTS = os.environ.get("JT_SHOTS") or __import__("tempfile").gettempdir()  # screenshots go here
import common, review, auto_scan, watcher
from http.server import HTTPServer
from playwright.sync_api import sync_playwright

# two saved jobs for My list
tr = common.Tracker()
if not tr.jobs:
    for i in (1, 2):
        tr.add({"company": f"SavedCo{i}", "title": f"Design Engineer {i}", "location": "Pittsburgh, PA",
                "link": f"https://example.com/saved/{i}", "status": "Saved", "applied": "No"})
    tr.save()
# New matches: two cards
s, rules, _ = review.view()
today = dt.datetime.combine(dt.date.today(), dt.time())
ROWS = [{"key": f"k{i}", "company": f"Co{i}", "title": f"Test Engineer {i}", "location": "Denver, CO", "loc_tier": 2,
         "found": today, "posted": today, "link": f"https://example.com/post/{i}", "fit": 5, "years": 1,
         "track": "Engineering", "action": None, "filtered": None} for i in range(2)]
real_view = review.view
review.view = lambda: (s, rules, ROWS)
# the automatic scan and Catch up, without macOS
state = {"on": False}
auto_scan.schedule_available = lambda: True
auto_scan.schedule_state = lambda: state["on"]
auto_scan.schedule_on = lambda: (state.update(on=True), (True, "On. It runs from 6:30 am each day."))[1]
auto_scan.schedule_off = lambda: (state.update(on=False), (True, "Off."))[1]
started = []
def fake_start(days, company=""):
    started.append((days, company))
    st = auto_scan.load(); st["catchup"] = {"state": "running", "started": dt.datetime.now().isoformat(timespec="seconds"),
                                            "company": company, "days": days}
    auto_scan.save(st)
    auto_scan.LOCK.write_text(str(os.getpid()))
    auto_scan.LOG.parent.mkdir(exist_ok=True)
    with open(auto_scan.LOG, "a") as f:
        f.write(f"[13:00] {auto_scan.CATCHUP_START}: the last {days} days.\n[13:01]   SpaceX (Greenhouse): 80 postings scanned, 5 possible matches  [1s]\n")
    return True, "Started."
auto_scan.start_catchup = fake_start
ws = watcher.load_state(); ws["gap"] = {"date": dt.date.today().isoformat(), "companies": 3, "days": 14}; watcher.save_state(ws)
for k in ("catchup",):
    st = auto_scan.load(); st.pop(k, None); auto_scan.save(st)

srv = HTTPServer(("127.0.0.1", 8796), review.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
ok = True
def check(label, got, want):
    global ok
    good = got == want
    ok &= good
    print(("PASS " if good else "FAIL ") + label + (f": {got}" if good else f": got {got}, want {want}"))

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1100, "height": 1000})
    pg.add_init_script("window.__opened=[];window.open=(u)=>{window.__opened.push(u);return null}")
    pg.goto("http://127.0.0.1:8796/"); pg.wait_for_selector(".card[data-i]")
    # long-break note
    note = pg.locator("#bnote")
    check("long-break note", note.count() == 1 and "came after a long break" in note.inner_text(), True)
    # Open posting on New matches: button and the O key
    check("Open posting button on cards", pg.locator('.card[data-i] button[data-a="open"]').count(), 2)
    pg.locator('.card[data-i="1"] button[data-a="open"]').click()
    pg.keyboard.press("k"); pg.keyboard.press("o"); pg.wait_for_timeout(200)
    check("opened the postings", pg.evaluate("window.__opened"), ["https://example.com/post/1", "https://example.com/post/0"])
    pg.click("#bok"); pg.wait_for_timeout(200)
    pg.reload(); pg.wait_for_selector(".card[data-i]")
    check("OK hides the note for good", pg.locator("#bnote").count(), 0)
    # Settings: Scans section
    pg.click('.tabs button[data-t="settings"]'); pg.wait_for_selector("#scanbox h3")
    box = lambda: pg.locator("#scanbox").inner_text()
    check("automatic scan shows Off", "Automatic daily scan\nOff" in box() or "Off Turn on" in box().replace("\n", " "), True)
    pg.click("#s_auto"); pg.wait_for_timeout(600)
    check("Turn on", (state["on"], "On" in box()), (True, True))
    check("catch-up choices", pg.locator("#s_cuco option").count() > 1, True)
    pg.screenshot(path=os.path.join(SHOTS, "scans_before.png"), full_page=True)
    pg.click("#s_cu"); pg.wait_for_timeout(1000)
    check("Catch up started (all companies)", started, [(60, "")])
    check("progress shown", "Catching up" in box() and "1 of" in box(), True)
    pg.screenshot(path=os.path.join(SHOTS, "scans_running.png"), full_page=True)
    # it finishes: the panel updates on its own
    st = auto_scan.load(); st["catchup"].update(state="done", finished=dt.datetime.now().isoformat(timespec="seconds"), found=5, best=3)
    auto_scan.save(st); auto_scan.LOCK.unlink()
    pg.wait_for_timeout(4800)
    check("finished line", "Last catch-up" in box() and "5 new match(es)" in box(), True)
    # My list: two plain buttons instead of Remove, and Open posting
    review.view = real_view
    pg.click('.tabs button[data-t="list"]'); pg.wait_for_selector("#list [data-id]")
    btns = pg.locator("#list [data-id]").first.locator("button[data-l]").all_inner_texts()
    check("My list buttons", [x for x in btns if x in ("Not interested", "Job closed / expired", "Open posting ↗", "Copy posting", "Remove")],
          ["Not interested", "Job closed / expired", "Open posting ↗", "Copy posting"])
    pg.locator('#list [data-id] button[data-l="open"]').first.click(); pg.wait_for_timeout(200)
    check("My list opens the posting", pg.evaluate("window.__opened")[-1].startswith("https://example.com/saved/"), True)
    pg.locator('#list [data-id] button[data-l="closed"]').first.click(); pg.wait_for_timeout(700)
    pend = [d for d in review.load_pending()["decisions"] if d["key"].endswith(":status")]
    check("Job closed recorded", [d.get("action") for d in pend], ["Job closed"])
    check("Undo offered", "Undo" in pg.locator("#msg").inner_text(), True)
    pg.screenshot(path=os.path.join(SHOTS, "mylist_btns.png"))
    b.close()
srv.shutdown()
print("ALL PASS" if ok else "SOME FAILED")
