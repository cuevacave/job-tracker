"""Item 3: the posting text of every job you decide on is kept for good (app/decision_texts.jsonl.gz), keyed like
decisions.csv; backfill from the cache (old entries too), the workbook and saved_postings; the Skipped tab still shows
a job's text once the 30-day cache has forgotten it, and says how many texts are kept. Pass "ui" for the board part."""
import sys, os, json, threading, datetime as dt
APP = sys.argv[1]; sys.path.insert(0, APP); os.chdir(APP)
UI = "ui" in sys.argv[2:]
SHOTS = os.environ.get("JT_SHOTS") or __import__("tempfile").gettempdir()
import common, sheets, review, kept_texts, watcher

ok = True
def check(label, got, want):
    global ok
    good = got == want
    ok &= good
    print(("PASS " if good else "FAIL ") + label + (f": {str(got)[:80]}" if good else f": got {got}, want {want}"))

TODAY = dt.date.today()
text = lambda name: f"{name} posting." + " Design and test mechanical parts." * 20
old = (TODAY - dt.timedelta(days=45)).isoformat()

# New Matches: five jobs, their text in the description cache (read today)
day = dt.datetime.combine(TODAY, dt.time())
rows = [{"key": f"k{i}", "company": f"Co{i}", "title": f"Engineer {i}", "location": "Pittsburgh, PA", "loc_tier": 1,
         "found": day, "posted": day, "link": f"https://example.com/job/{i}"} for i in range(5)]
tr = common.Tracker(); tr.ensure_settings_rows()
sheets.write_new_matches(tr.wb, [{k: r.get(k) for k in sheets.NM_KEYS} for r in rows], n_new=0)
saved = tr.add({"company": "SavedCo", "title": "Design Engineer", "location": "Pittsburgh, PA", "status": "Saved",
                "applied": "No", "link": "https://example.com/saved/1", "description": text("SavedCo")})
tr.save()
cache = {r["link"]: {"d": TODAY.isoformat(), "t": text(r["company"])} for r in rows}
watcher.DESC_CACHE.write_text(json.dumps(cache))

# decisions on the board
review.decide({"keys": ["k0"], "action": "skip", "reason": "not my field"})
review.decide({"keys": ["k1"], "action": "add"})
review.decide({"keys": ["k2"], "action": "interesting", "reason": "someday"})
review.decide({"keys": ["k3"], "action": "later"})
review.decide({"keys": ["k0"], "action": "skip", "reason": "again"})  # same job twice: one text
review.list_act({"id": saved["id"], "action": "star"})
kept = kept_texts.load()
check("Skip, Add, Interesting and Top pick kept",
      sorted(kept), sorted(["k0", "k1", "k2", f"job:{saved['id']}:star"]))
check("text is the posting's", kept["k0"]["t"], text("Co0"))
check("Top pick text from the workbook", kept[f"job:{saved['id']}:star"]["t"], text("SavedCo"))
check("Later keeps nothing", "k3" in kept, False)
check("Row column has no description", all("description" not in (d.get("Row") or "") for d in review.read_decisions()), True)

# jobs decided before texts were kept: three sources, then nothing more on a second run
kept_texts.FILE.unlink()
kept_texts._MEM["mtime"] = None
review.apply_now()  # the decisions above go to the workbook (k1's job can't be read here: it stays marked Add)
cache["https://example.com/job/0"]["d"] = old  # past 30 days: the scan's reader drops it, the backfill doesn't
del cache["https://example.com/job/2"]
watcher.DESC_CACHE.write_text(json.dumps(cache))
check("scan's reader forgot the old one", "https://example.com/job/0" in watcher._load_desc_cache(), False)
review.SAVED.mkdir(exist_ok=True)
(review.SAVED / "x_Co2.txt").write_text("Co2 - Engineer 2\nLocation: Pittsburgh, PA\nLink: https://example.com/job/2\n"
                                       "Saved: today\n\n\n" + text("Co2"), encoding="utf-8")
review.view()
n = review.backfill_texts(review._VIEW["jobs"])
kept = kept_texts.load()
check("backfill count", n, 4)
check("backfill sources", {k: e["src"] for k, e in kept.items()},
      {"k0": "cache", "k1": "cache", "k2": "saved_postings", f"job:{saved['id']}:star": "workbook"})
check("second backfill adds nothing", review.backfill_texts(review._VIEW["jobs"]), 0)
check("counts", kept_texts.counts(review.read_decisions()), (4, 4))

# the Skipped tab once the cache has forgotten the job
watcher.DESC_CACHE.write_text(json.dumps({}))
s, cs, _ = review.cards("skipped")
card = review.card_json(cs[0], s)
check("Skipped card keeps its text", card["description"], text("Co0"))

if UI:
    from http.server import HTTPServer
    from playwright.sync_api import sync_playwright
    srv = HTTPServer(("127.0.0.1", 8797), review.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1100, "height": 900})
        pg.goto("http://127.0.0.1:8797/"); pg.wait_for_timeout(1000)
        pg.click('.tabs button[data-t="skipped"]'); pg.wait_for_timeout(1000)
        check("count line", pg.locator("#kept").inner_text().startswith("Posting text kept for 4 of 4 jobs"), True)
        body = pg.locator(".card[data-i]").first.inner_text()
        check("card shows the kept text", "Co0 posting." in body or pg.locator(".card[data-i] .desc").count() > 0, True)
        pg.screenshot(path=os.path.join(SHOTS, "kept_texts_skipped.png"), full_page=True)
        b.close()
    srv.shutdown()
print("ALL PASS" if ok else "SOME FAILED")
