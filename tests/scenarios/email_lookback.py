"""Looking further back once: confirmations from before the tracker add those applications (with their requisition
ID), never onto a same-title posting that's a different requisition or was posted later; the emails still waiting
on My Job Board get the added jobs as guesses."""
import sys, os, datetime as dt
from email.message import EmailMessage
APP = sys.argv[1]; sys.path.insert(0, APP); os.chdir(APP)
T = dt.date.today()
D = lambda n: T - dt.timedelta(days=n)
sys.argv = [sys.argv[0], "--since", (T - dt.timedelta(days=150)).isoformat()]
import common, check_email as ce, email_review as er, email_match as em

ok = True
def check(label, got, want):
    global ok
    good = got == want
    ok &= good
    print(("PASS " if good else "FAIL ") + label + (f": {got}" if good else f": got {got}, want {want}"))

def mail(uid, days, frm, subject, body):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = frm, "me@example.com", subject
    m["Date"] = (dt.datetime.now().astimezone() - dt.timedelta(days=days)).strftime("%a, %d %b %Y %H:%M:%S %z")
    m["Message-ID"] = f"<l{uid}@example.com>"
    m.set_content(body)
    return m.as_bytes()
WD = "Zentro Labs <zentro@myworkday.com>"
ALL = {
    b"1": (100, mail(1, 100, WD, "Thank you for applying to Zentro Labs",
                     "Thank you for applying for the Optical Widget Engineer position (Job ID: J-00351770).")),
    b"2": (95, mail(2, 95, WD, "Thank you for applying to Zentro Labs",
                    "Thank you for applying for the Mechanical Engineer position (Job ID: J-00352532).")),
    b"3": (30, mail(3, 30, "Zentro Labs <noreply@hirevue.com>", "Invitation to HireVue - J-00352532 Mechanical Engineer at Zentro Labs",
                    "Please complete your HireVue interview.")),
    b"4": (10, mail(4, 10, WD, "Update on your application: Optical Widget Engineer at Zentro Labs",
                    "Unfortunately, we have decided not to move forward.")),
}
class FakeIMAP:
    def select(self, *a, **k): return "OK", [b""]
    def logout(self): pass
    def uid(self, cmd, arg, *rest):
        if cmd == "search":  # SINCE dd-Mon-YYYY
            since = dt.datetime.strptime(rest[-1], "%d-%b-%Y").date()
            return "OK", [b" ".join(u for u, (d, _) in ALL.items() if T - dt.timedelta(days=d) >= since)]
        return "OK", [(b"1 (UID " + u + b" BODY[] {1}", ALL[u][1]) for u in arg.split(b",")]
class NoAI:
    model, reason, enabled = "", "off", False
    def __init__(self, s): pass
ce.load_accounts, ce.get_password, ce.connect, ce.AI = lambda: ["me@example.com"], lambda a: "x", lambda a, p: FakeIMAP(), NoAI

W = "https://zentro.wd1.myworkdayjobs.com/ext/job/Boston"
tr = common.Tracker()
tr.add({"company": "Zentro Labs", "title": "Optical Widget Engineer", "status": "Saved", "applied": "No",
        "posted": D(20), "link": f"{W}/Optical-Widget-Engineer_J-00349909"})
tr.add({"company": "Zentro Labs", "title": "Mechanical Engineer", "status": "Saved", "applied": "No",
        "posted": D(40), "link": f"{W}/Mechanical-Engineer_J-00356196"})
tr.save(); common.save_state({})
OW, ME = (str(j["id"]) for j in common.Tracker().jobs)

check("the rules: another requisition ID", em.ruled_out({"link": f"{W}/x_J-00356196"}, {"352532"}, D(30)), True)
check("the rules: posted after the email", em.ruled_out({"posted": D(20)}, set(), D(100)), True)
check("the rules: the same ID", em.ruled_out({"link": f"{W}/x_J-00352532"}, {"352532"}, D(30)), False)

# a normal run (60 days): the HireVue email names another requisition, so the Saved Mechanical Engineer isn't it
ce.SINCE = None
ce.main()
d = er.load()
w = {i["subject"][:22]: i for i in er.waiting(d)}
check("normal run: both later emails wait", sorted(w), ["Invitation to HireVue ", "Update on your applica"])
check("the HireVue email doesn't suggest the other requisition", ME in w["Invitation to HireVue "]["options"], False)

# looking further back, once
ce.SINCE = T - dt.timedelta(days=150)
ce.CHANGES[:] = []
ce.main()
jobs = common.Tracker().jobs
added = {j["title"]: j for j in jobs if str(j["id"]) not in (OW, ME)}
check("older applications added", sorted(added), ["Mechanical Engineer", "Optical Widget Engineer"])
check("with the date applied", common.to_date(added["Optical Widget Engineer"]["date_applied"]).isoformat()[:10], D(100).isoformat())
check("with the requisition ID", common.job_ref("", added["Mechanical Engineer"].get("description")), "J-00352532")
by = {str(j["id"]): j for j in jobs}
check("the same-title postings are untouched", (by[OW]["status"], by[ME]["status"]), ("Saved", "Saved"))
d = er.load()
w = {i["subject"][:22]: i for i in er.waiting(d)}
check("waiting emails get the added jobs as guesses",
      (w["Update on your applica"]["options"][0], w["Invitation to HireVue "]["options"][0]),
      (str(added["Optical Widget Engineer"]["id"]), str(added["Mechanical Engineer"]["id"])))
check("and say why", w["Update on your applica"]["why"].startswith("New guesses from jobs added since"), True)
check("the next normal run is back to normal", common.load_state()["last_run"]["me@example.com"], T.isoformat())
print("ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
