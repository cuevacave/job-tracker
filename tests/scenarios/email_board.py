"""My Job Board's Emails tab: Check Email's questions (which job is this email about?) and the emails it matched by
itself. An answer updates the job on Save and is remembered: the same conversation, or the same recruiter, goes to that
job next time. "Wrong job?" moves an update to the right job. Pass "ui" for the board part (headless browser)."""
import sys, os, json, threading, datetime as dt
from email.message import EmailMessage
APP = sys.argv[1]; sys.path.insert(0, APP); os.chdir(APP)
UI = "ui" in sys.argv
SHOTS = os.environ.get("JT_SHOTS") or __import__("tempfile").gettempdir()
import common, check_email as ce, email_review as er, review

ok = True
def check(label, got, want):
    global ok
    good = got == want
    ok &= good
    print(("PASS " if good else "FAIL ") + label + (f": {got}" if good else f": got {got}, want {want}"))

T = dt.date.today()
D = lambda n: T - dt.timedelta(days=n)
def mail(uid, days, frm, subject, body, refs=""):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = frm, "me@example.com", subject
    m["Date"] = (dt.datetime.now().astimezone() - dt.timedelta(days=days)).strftime("%a, %d %b %Y %H:%M:%S %z")
    m["Message-ID"] = f"<b{uid}@example.com>"
    if refs: m["References"] = refs
    m.set_content(body)
    return m.as_bytes()
REC = "Pat Lee <pat.lee@zentrolabs.com>"
MAILS = {}
class FakeIMAP:
    def select(self, *a, **k): return "OK", [b""]
    def logout(self): pass
    def uid(self, cmd, arg, *rest):
        if cmd == "search": return "OK", [b" ".join(MAILS)]
        return "OK", [(b"1 (UID " + u + b" BODY[] {1}", MAILS[u]) for u in arg.split(b",")]
ce.load_accounts, ce.get_password, ce.connect = lambda: ["me@example.com"], lambda a: "x", lambda a, p: FakeIMAP()
class NoAI:
    model, reason, enabled = "", "off", False
    def __init__(self, s): pass
ce.AI = NoAI

tr = common.Tracker()
for t, days, loc in (("Technical Sales Representative", 20, "Boston, Massachusetts, United States"),
                     ("Technical Sales Representative (New Grad)", 18, "Austin, Texas, United States"),
                     ("Manufacturing Engineer", 15, "Boston, Massachusetts, United States")):
    tr.add({"company": "Zentro Labs", "title": t, "applied": "Yes", "status": "Applied", "date_applied": D(days),
            "last_update": D(days), "link": f"https://example.com/z/{days}", "location": loc,
            "pay_min": 70000, "pay_max": 90000, "pay_unit": "Year"})
tr.add({"company": "Brightwell", "title": "Quality Engineer", "applied": "Yes", "status": "Applied",
        "date_applied": D(25), "last_update": D(25), "link": "https://example.com/b"})
tr.save(); common.save_state({})
ids = {j["title"]: str(j["id"]) for j in common.Tracker().jobs}
TSR, NG, ME, QE = (ids[k] for k in ("Technical Sales Representative", "Technical Sales Representative (New Grad)",
                                    "Manufacturing Engineer", "Quality Engineer"))

MAILS.update({
    b"1": mail(1, 10, REC, "Zentro Labs | Video Interview Confirmation", "Looking forward to our video interview on Thursday."),
    b"2": mail(2, 6, "Brightwell Careers <brightwell@myworkday.com>", "Update on your Quality Engineer application",
               "Unfortunately, we have decided not to move forward with your application."),
    b"3": mail(3, 5, "Zentro Labs <zentro@myworkday.com>", "An update on your application",
               "Unfortunately, we are not moving forward."),
    b"6": mail(6, 9, REC, "Zentro Labs | Video Interview Moved", "Looking forward to our video interview on Friday instead."),
    b"7": mail(7, 8, "Zentro - Kim Ray <sched42@zentrolabs.onmicrosoft.com>", "Confirmed: Phone Interview", "See you then."),
    b"8": mail(8, 7, "Zentro - Lu Fox <sched42@zentrolabs.onmicrosoft.com>", "Confirmed: Phone Interview", "Talk soon."),
})
ce.main()
d = er.load()
asks = er.waiting(d)
check("the emails that ask which job", sorted(i["subject"] for i in asks),
      ["An update on your application", "Confirmed: Phone Interview", "Confirmed: Phone Interview",
       "Zentro Labs | Video Interview Confirmation", "Zentro Labs | Video Interview Moved"])
iv = next(i for i in asks if "Video" in i["subject"])
check("its guesses are the Zentro applications", sorted(iv["options"]), sorted([TSR, NG, ME]))
check("a few lines of the email are kept", iv["snippet"].startswith("Looking forward"), True)
zj = [j for j in common.Tracker().jobs if j["company"] == "Zentro Labs"]
check("a city named in the email points to one job", er.hints({"subject": "Interview", "body": "x " * 900 + "our Austin office"}, zj), {NG: "Austin"})
check("a city every job has points to none", er.hints({"subject": "Interview", "body": "Boston or Austin"}, zj), {})
auto = [i for i in d["items"].values() if i["kind"] == "auto"]
check("the clear one was matched by itself", [(i["job"], i["cat"]) for i in auto], [(QE, "Rejected")])

e = review.emails_json()
check("board: waiting count", e["emails"], 5)
card = next(x for x in e["ask"] if "Video" in x["subject"])
check("board: guesses listed with status and date", [(o["status"], bool(o["applied"])) for o in card["options"]][0], ("Applied", True))
check("board: what tells them apart", sorted((o["location"], o["pay"]) for o in card["options"])[0], ("Austin, Texas", "$70,000 - $90,000/yr"))
check("board: dropdown has every application", len(e["all_jobs"]), 4)

# one answer settles the same recruiter's other waiting email; a shared scheduling mailbox counts by name
kim = next(i for i in asks if "Kim" in i["from_name"])
r1 = review.email_answer({"id": kim["id"], "job": ME})
d = er.load()
check("a scheduling mailbox: only that recruiter's email", (r1["also"], next(i for i in d["items"].values() if "Lu Fox" in i["from_name"])["answer"]), (0, None))
review.email_answer({"id": kim["id"], "job": None})
lu = next(i for i in asks if "Lu Fox" in i["from_name"])
for x in (kim, lu):
    review.email_answer({"id": x["id"], "job": "none"})
sched = next(i for i in asks if "Moved" in i["subject"])
stale = er.load()  # Check Email's copy, taken before I answer on the board
review.email_answer({"id": iv["id"], "job": TSR})
stale["items"]["<new@example.com>"] = dict(iv, id="<new@example.com>")
er.merge_save(stale)
d = er.load()
check("an answer given while Check Email runs is kept", (d["items"][iv["id"]]["answer"], "<new@example.com>" in d["items"]), (TSR, True))
review.email_answer({"id": iv["id"], "job": None}); d["items"].pop("<new@example.com>"); d = er.load()
d["items"].pop("<new@example.com>"); er.save(d)
# answer: the interview was for the New Grad role; the rejection isn't about a job I track
r1 = review.email_answer({"id": iv["id"], "job": NG})
d = er.load()
check("the same recruiter's other email is answered too", (r1["also"], d["items"][sched["id"]]["answer"], d["items"][sched["id"]]["by_why"]), (1, NG, "same recruiter"))
review.email_answer({"id": iv["id"], "job": TSR}); review.email_answer({"id": iv["id"], "job": None})
check("taking it back takes both back", er.load()["items"][sched["id"]]["answer"], None)
review.email_answer({"id": iv["id"], "job": NG})
rej = next(i for i in asks if "An update" in i["subject"])
review.email_answer({"id": rej["id"], "job": "none"})
check("answers wait for Save", review.status()["pending"], 4)
check("nothing waits any more", review.status()["emails"], 0)
# "Wrong job?": the Brightwell rejection was really... still Brightwell's QE; test with a moved one instead
tr = common.Tracker()
tr.add({"company": "Brightwell", "title": "Test Engineer", "applied": "Yes", "status": "Applied", "date_applied": D(25),
        "last_update": D(25), "link": "https://example.com/b2"})
tr.save()
TE = str(max(int(j["id"]) for j in common.Tracker().jobs))
qid = auto[0]["id"]
review.email_answer({"id": qid, "job": TE})
r = review.apply_now()
check("Save says so", "6 email answer(s) saved" in r["message"], True)
jobs = {str(j["id"]): j for j in common.Tracker().jobs}
check("picked job gets the interview", (jobs[NG]["status"], jobs[TSR]["status"]), ("Interview", "Applied"))
check("wrong job put back", jobs[QE]["status"], "Applied")
check("right job gets the rejection", jobs[TE]["status"], "Rejected")
wb = common.Tracker().wb
done = [r[8] for r in wb["Needs Review"].iter_rows(min_row=2, values_only=True) if r[3] and "Confirmation" in r[3]]
check("Needs Review row marked done", done, ["Yes"])
d = er.load()
check("how it's doing: right job among its guesses 1 of 4 times, 1 of its own fixed (an email answered along with another isn't counted)",
      d["stats"], {"asked": 4, "among": 1, "auto_fixed": 1})
check("recruiter remembered, shared senders not", sorted(d["senders"]), ["pat.lee@zentrolabs.com|pat lee"])

# next run: a new email from the same recruiter, and a reply in the same conversation, go to the New Grad job
MAILS.clear()
MAILS.update({
    b"4": mail(4, 1, REC, "Next steps", "Can you do a second interview on Monday?"),
    b"5": mail(5, 1, "Someone <someone@zentrolabs.com>", "RE: Zentro Labs | Video Interview Confirmation",
               "Adding my colleague for the interview.", "<b1@example.com>"),
})
ce.CHANGES[:] = []
ce.main()
d = er.load()
check("nothing new to ask", len(er.waiting(d)), 0)
newer = sorted((i["subject"], i["job"], i["why"]) for i in d["items"].values() if i["date"] == (T - dt.timedelta(days=1)).isoformat())
check("recruiter and conversation remembered", [(s, j) for s, j, _ in newer],
      [("Next steps", NG), ("RE: Zentro Labs | Video Interview Confirmation", NG)])
check("why says so", any("recruiter you matched" in w for _, _, w in newer), True)
check("no email text beyond the excerpt", all(len(i["snippet"]) <= 600 for i in d["items"].values()), True)

if UI:
    from http.server import HTTPServer
    from playwright.sync_api import sync_playwright
    # put one question back so the screenshot shows both parts
    d = er.load(); x = d["items"][iv["id"]]; x.update(answer=None, saved=False, counted=None, hints={NG: "Austin"}); er.save(d)
    srv = HTTPServer(("127.0.0.1", 8792), review.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1100, "height": 900})
        pg.goto("http://127.0.0.1:8792/"); pg.wait_for_timeout(800)
        check("tab shows the count", pg.locator("#etab").inner_text().replace("\n", " "), "Emails 1")
        pg.click("#etab"); pg.wait_for_timeout(800)
        c = pg.locator(".em").first
        check("card shows the subject", "Video Interview Confirmation" in c.inner_text(), True)
        check("guess buttons", c.locator("button[data-pick]").count(), 4)  # 3 guesses + Not about a job
        check("each guess shows its location", c.locator(".opt .od").first.inner_text().split(" · ")[0] in ("Boston, Massachusetts", "Austin, Texas"), True)
        check("the job the email names is marked", c.locator(".opt.hit").inner_text().count("The email mentions Austin"), 1)
        pg.screenshot(path=os.path.join(SHOTS, "emails_tab.png"), full_page=True)
        c.locator("select[data-sel]").select_option(QE); pg.wait_for_timeout(800)
        check("pick from the dropdown", "You picked: Brightwell" not in pg.locator(".em").first.inner_text() and "#" + QE + " Quality Engineer" in pg.locator(".em").first.inner_text(), True)
        check("count goes away", pg.locator("#etab").inner_text(), "Emails")
        pg.locator(".em").first.locator("[data-undo]").click(); pg.wait_for_timeout(800)
        check("undo", pg.locator(".em").first.locator("select[data-sel]").count(), 1)
        pg.locator(".em.auto [data-wrong]").first.click(); pg.wait_for_timeout(300)
        check("Wrong job? opens the picker", pg.locator(".em.auto select[data-sel]").count(), 1)
        check("with the company's other applications as buttons", pg.locator(".em.auto button[data-pick]").count(), 3)
        pg.screenshot(path=os.path.join(SHOTS, "emails_wrong_job.png"), full_page=True)
        b.close()
    srv.shutdown()
print("ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
