"""Emails about applications the tracker doesn't have, or has without a title: titles come from the confirmation
emails, the board says what each email names, and "an application that's missing here" adds it (once) on Save.
Pass "ui" for the board part (headless browser)."""
import sys, os, threading, datetime as dt
APP = sys.argv[1]; sys.path.insert(0, APP); os.chdir(APP)
UI = "ui" in sys.argv
SHOTS = os.environ.get("JT_SHOTS") or __import__("tempfile").gettempdir()
import common, check_email as ce, email_review as er, email_match as em, review

ok = True
def check(label, got, want):
    global ok
    good = got == want
    ok &= good
    print(("PASS " if good else "FAIL ") + label + (f": {got}" if good else f": got {got}, want {want}"))

T = dt.date.today()
D = lambda n: T - dt.timedelta(days=n)

# titles and requisition IDs, as employers write them
for label, args, want in (
        ("subject", ("Optical Widget Engineer at Zentro Labs: Thank you for applying",), "Optical Widget Engineer"),
        ("'pursuing the'", ("Opportunity; 8763", "devoted to pursuing the Advanced Mechanical Engineer position, Requisition number 8763 with Us"), "Advanced Mechanical Engineer"),
        ("number before it", ("Thanks", "your interest in the 2026-74866 Mechanical Engineer position with Us"), "Mechanical Engineer"),
        ("'for job:'", ("You've started!", "starting your application for job: Test Engineer If you lose track"), "Test Engineer"),
        ("company after a dash", ("Design Engineer - Zentro", "", "Zentro"), "Design Engineer"),
        ("no title", ("Thank you for applying to Zentro!", "We got it."), "")):
    check("title from " + label, em.title_in(*args), want)
check("requisition 'number 8763'", em.ref_in({"subject": "x", "body": "Requisition number 8763 with Us"}), "8763")
check("requisition 2026-74866", em.ref_in({"subject": "Req 2026-74866 - Engineer", "body": ""}), "2026-74866")
check("two IDs: neither is taken", em.ref_in({"subject": "J-00351111 or J-00352222", "body": ""}), "")

# applications the look-back added without a title
NOTE = "Auto-added from an application confirmation email."
tr = common.Tracker()
def stub(company, title, subject, days=90, **k):
    return tr.add({"company": company, "title": title, "applied": "Yes", "status": "Ghosted", "date_applied": D(days),
                   "last_update": D(days), "notes": NOTE, "email_log": f"{D(days)} Applied: {subject}", **k})
ow = stub("Zentro Labs", None, "Optical Widget Engineer at Zentro Labs: Thank you for applying")
m1 = stub("Zentro Labs", None, "Mechanical Engineer at Zentro Labs: Thank you for applying")
m2 = stub("Zentro Labs", None, "Mechanical Engineer at Zentro Labs: Thank you for applying")
br = stub("Brightwell", None, "Thank you for applying to Brightwell")
dv = stub("Brightwell", "Development Engineer-590087", "Thank you for your application")
mine = tr.add({"company": "Zentro Labs", "title": "My own name for it", "applied": "Yes", "status": "Applied", "date_applied": D(5)})
wrong = tr.add({"company": "Zentro Labs", "title": "Mechanical Engineer", "applied": "No", "status": "Saved",
                "link": "https://zentro.wd1.myworkdayjobs.com/ext/job/Boston/Mechanical-Engineer_J-00356196"})
tr.save(); common.save_state({})
OW, M1, M2, BR, DV, MINE, WR = (str(j["id"]) for j in (ow, m1, m2, br, dv, mine, wrong))
jobs = common.Tracker().jobs
by = {str(j["id"]): j for j in jobs}

# waiting emails, with the guesses they had before
d = er.load()
def ask(n, days, subject, body, cat="Rejected", company="Zentro Labs", options=(), name="Zentro Labs", addr="zentro@myworkday.com"):
    m = {"msgid": f"<e{n}@example.com>", "date": D(days), "from_name": name, "from_addr": addr, "shared_sender": True,
         "subject": subject, "body": body, "refs": []}
    er.add(d, m, cat, "ask", options=[by[o] for o in options], why="It could be #1 None", company=company)
    return m["msgid"]
stubs = [OW, M1, M2]
e1 = ask(1, 20, "Update on your application: Optical Widget Engineer at Zentro Labs", "Unfortunately no.", options=stubs)
e2 = ask(2, 40, "Invitation to HireVue - J-00352532 Mechanical Engineer at Zentro Labs", "Record it.", "Assessment", options=stubs + [WR])
e3 = ask(3, 35, "Thank you for completing your HireVue interview - J-00352532 Mechanical Engineer at Zentro Labs", "Done.", "Assessment", options=stubs + [WR])
NNL = dict(company="Northlake Nuclear", name="Northlake Nuclear", addr="noreply@x.ns2cloud.com")
e4 = ask(4, 30, "Northlake Nuclear Job Opportunity; 8763", "Thank you for pursuing the Advanced Mechanical Engineer position, Requisition number 8763 with Us. Regretfully no.", **NNL)
GD = dict(company="", name="General Gizmo Systems @ icims", addr="gg@talent.icims.com")
e5 = ask(5, 60, "You've started your job application!", "Thanks for starting your application for job: Test Engineer If you lose track", "Applied", **GD)
e6 = ask(6, 57, "General Gizmo Systems Req 2026-74866 - Test Engineer", "Thank you for your interest in the 2026-74866 Test Engineer position with Us.", **GD)
er.save(d)

# what a Check Email run does
tr = common.Tracker()
ce.fix_titles(tr.jobs)
d = er.load(); er.refresh(d, tr.jobs); er.save(d); tr.save()
by = {str(j["id"]): j for j in common.Tracker().jobs}
check("titles filled in", [by[i]["title"] for i in (OW, M1, M2)], ["Optical Widget Engineer", "Mechanical Engineer", "Mechanical Engineer"])
check("a number stuck to a title becomes its requisition ID", (by[DV]["title"], common.job_ref("", by[DV]["description"])), ("Development Engineer", "590087"))
check("nothing to go on: stays empty; my own titles stay", (by[BR].get("title"), by[MINE]["title"]), (None, "My own name for it"))
check("running it again changes nothing", len(ce.fix_titles(common.Tracker().jobs)), 0)
it = er.load()["items"]
check("a guess that has a title now narrows to one", it[e1]["options"], [OW])
check("the other requisition is no longer a guess", it[e2]["options"], [M1, M2])
check("no guess: says it can be added", it[e4]["options"], [])
again = er.load()
check("matching them again changes nothing", er.refresh(again, common.Tracker().jobs), 0)

cards = {c["id"]: c for c in review.emails_json()["ask"]}
check("what the email names", (cards[e4]["said"]["title"], cards[e4]["said"]["ref"]), ("Advanced Mechanical Engineer", "8763"))
check("company from the sender", cards[e6]["said"]["company"], "General Gizmo Systems")
check("a link to look it up, with nothing of mine in it", ("8763" in cards[e4]["said"]["search"], "example.com" in cards[e4]["said"]["search"]), (True, False))
check("look-alikes are pointed out", (cards[e2]["twins"], cards[e1]["twins"]), ([M1, M2], []))
check("a job without a title shows its email's subject", "Thank you for applying to Brightwell" in review._job_brief(by[BR])["title"], True)

NEW = lambda i, **k: {"id": i, "job": "new", "new": {**{x: cards[i]["said"][x] for x in ("company", "title", "ref")}, **k}}
check("a title is needed", "error" in review.email_answer(NEW(e4, title="")), True)
check("applied after the email: refused", "error" in review.email_answer(NEW(e4, applied=T.isoformat())), True)
check("nothing pending from those", review.status()["pending"], 0)
review.email_answer(NEW(e4, applied=D(70).isoformat()))
review.email_answer(NEW(e4)); review.email_answer({"id": e4, "job": None})
check("taking it back", er.load()["items"][e4]["answer"], None)
review.email_answer(NEW(e4, applied=D(70).isoformat()))
review.email_answer(NEW(e5)); review.email_answer(NEW(e6))
review.email_answer({"id": e2, "job": M1})
check("Save", "4 email answer(s) saved" in review.apply_now()["message"], True)
jobs = common.Tracker().jobs
nn = [j for j in jobs if j["company"] == "Northlake Nuclear"]
gg = [j for j in jobs if j["company"] == "General Gizmo Systems"]
check("added with its status, date and ID", [(j["title"], j["status"], str(j["date_applied"])[:10], common.job_ref("", j["description"])) for j in nn],
      [("Advanced Mechanical Engineer", "Rejected", D(70).isoformat(), "8763")])
check("two emails about one application add it once", [(j["title"], j["status"], common.job_ref("", j["description"])) for j in gg],
      [("Test Engineer", "Rejected", "2026-74866")])
m1 = next(j for j in jobs if str(j["id"]) == M1)
check("the job I picked learns its requisition ID", common.job_ref("", m1["description"]), "J-00352532")
check("so the other email about it has one guess", er.load()["items"][e3]["options"], [M1])
check("nothing is answered for me", er.load()["items"][e3]["answer"], None)
nid = str(nn[0]["id"])
x = em.match(jobs, {"subject": "Job 8763", "body": "Requisition number 8763", "from_name": "Northlake Nuclear", "from_addr": "noreply@x.ns2cloud.com", "shared_sender": True}, "Northlake Nuclear", T, "Rejected")
check("a later email finds the added job", str((x.job or {}).get("id")), nid)

if UI:
    from http.server import HTTPServer
    from playwright.sync_api import sync_playwright
    d = er.load()
    by = {str(j["id"]): j for j in jobs}
    e7 = ask(7, 10, "Northlake Nuclear Job Opportunity; 8596", "Thank you for pursuing the Test Engineer, Associate position, Requisition number 8596 with Us.", **NNL)
    e8 = ask(8, 12, "Update on your application: Mechanical Engineer at Zentro Labs", "Unfortunately no.", options=[M1, M2])
    er.save(d)
    srv = HTTPServer(("127.0.0.1", 8794), review.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1100, "height": 900})
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto("http://127.0.0.1:8794/"); pg.wait_for_timeout(800)
        pg.click("#etab"); pg.wait_for_timeout(800)
        c = pg.locator(f'.em[data-id="{e7}"]')
        check("card says what the email names", "Test Engineer, Associate · Req 8596" in c.inner_text(), True)
        c.locator(".btns [data-new]").click(); pg.wait_for_timeout(300)
        check("form is filled in from the email", [c.locator(f'[data-n="{k}"]').input_value() for k in ("company", "title", "ref")],
              ["Northlake Nuclear", "Test Engineer, Associate", "8596"])
        pg.screenshot(path=os.path.join(SHOTS, "emails_add_missing.png"), full_page=True)
        c.locator("[data-addnew]").click(); pg.wait_for_timeout(800)
        check("shown as picked", "a new application: Test Engineer, Associate (Northlake Nuclear)" in c.inner_text(), True)
        c.locator("[data-undo]").click(); pg.wait_for_timeout(800)
        check("undo", c.locator(".btns [data-new]").count(), 1)
        check("no page errors", errs, [])
        b.close()
    srv.shutdown()
print("ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
