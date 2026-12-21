"""Check Email picks the right job: requisition IDs, conversations, titles, dates, employers' other names; asks when
several fit. Email types, dated rounds, and the AI only for unclear emails, with its answers kept."""
import sys, os, types, datetime as dt
from email.message import EmailMessage
APP = sys.argv[1]; sys.path.insert(0, APP); os.chdir(APP)
import common, check_email as ce, email_match as em

ok = True
def check(label, got, want):
    global ok
    good = got == want
    ok &= good
    print(("PASS " if good else "FAIL ") + label + (f": {got}" if good else f": got {got}, want {want}"))

T = dt.date.today()
D = lambda n: T - dt.timedelta(days=n)  # n days ago
def J(i, company, title, applied=None, status=None, **k):
    return {"id": i, "company": company, "title": title, "applied": "Yes" if applied is not None else "No",
            "status": status or ("Applied" if applied is not None else "Saved"),
            "date_applied": D(applied) if applied is not None else None, **k}
def M(subject, body="", name="", addr="no-reply@example.com"):
    dom = addr.split("@")[-1]
    return {"subject": subject, "body": body, "from_name": name, "from_addr": addr,
            "shared_sender": any(a in dom for a in ce.ATS_DOMAINS)}
def who(jobs, m, when, cat="Rejected"):
    x = em.match(jobs, m, ce.guess_company(m), when, cat)
    return x.job["id"] if x.kind == "job" else x.kind

acme = [J(1, "Acme Medical", "R&D Engineer II", 1), J(2, "Acme Medical", "Quality Engineer II", 20),
        J(3, "Acme Medical", "Simulated Use Test Engineer 2", 5), J(4, "Acme Medical", "Mechanical Engineer", 40),
        J(5, "Acme Medical", "Mechanical Engineer", 10), J(6, "Acme Medical", "Optical Design Engineer"),
        J(7, "Acme Medical", "Quality Engineer", 21, link="https://acme.wd1.myworkdayjobs.com/x/job/Erie/QE_R45821-1")]
A = dict(name="Acme Medical", addr="acme@myworkday.com")
check("title in the subject", who(acme, M("Application Update: Quality Engineer II", **A), D(3)), 2)
check("requisition ID beats the title", who(acme, M("Update | R45821 Quality Engineer II", **A), D(3)), 7)
check("not a job applied to later", who(acme, M("Application Update: R&D Engineer II - Erie, PA (Onsite)", **A), D(11)), "other")
check("a job that isn't on the tracker", who(acme, M("Your Status for Quality Engineer 3 - Catheters.", "Simulated use of Mechanical Engineer", **A), D(2)), "other")
check("same title twice, by date", who(acme, M("Update: Mechanical Engineer at Acme Medical", **A), D(30)), 4)
check("same title twice, both open: asks", who(acme, M("Update: Mechanical Engineer at Acme Medical", **A), D(2)), "several")
closed = [dict(j, status="Rejected") if j["id"] == 4 else j for j in acme]
check("same title twice, one closed: the open one", who(closed, M("Update: Mechanical Engineer at Acme Medical", **A), D(2)), 5)
check("doesn't say which: asks", who(acme, M("An update on your application", "We went another way.", **A), D(2)), "several")
check("title in the email's text", who(acme, M("An update", "Thank you for applying to the Quality Engineer II position.", **A), D(2)), 2)
check("never applied to: not changed", who(acme, M("Update: Optical Design Engineer at Acme Medical", **A), D(2)), "unapplied")
check("'Engineer' isn't 'Engineer II'", em.find_title("Mechanical Engineer", em.toks("the Mechanical Engineer II role")), 0.0)

names = [J(10, "Hatchi Global", "Integration Test Engineer", None, "Expired"), J(11, "Hatchi Rail", "Supplier Quality Engineer", 10),
         J(12, "Naval Reactor Lab", "Mechanical Engineer, Entry Level", 10), J(13, "Quallcom (referral)", "Reliability Engineer", 20),
         J(14, "Applied Widgets", "Test Engineer", 10), J(15, "General Dynamo", "Test Engineer", 10), J(16, "Smith+Nephew", "R&D Engineer", 10)]
check("one employer, two names", who(names, M("Application Received for Supplier Quality Engineer", name="Hatchi Global HR", addr="hatchi@myworkday.com"), D(10), "Applied"), 11)
naval = M("Naval Reactor Laboratory Job Opportunity; 1234", name="Naval Reactor Laboratory", addr="recruiting-noreply@unnpp.ns2cloud.com")
check("Lab / Laboratory", who(names, naval, D(5)), 12)
check("an email service is never the company", ce.guess_company(naval), "Naval Reactor Laboratory")
check("company before the @", who(names, M("Successfully submitted application", addr="quallcom@myworkday.com"), D(20), "Applied"), 13)
check("'General' alone isn't an employer", who(names, M("Test Engineer", name="General Motorworks Careers", addr="careers@general-motorworks.com"), D(5)), "none")
check("a person called Smith isn't Smith+Nephew", who(names, M("Quick question", "Free to talk?", name="Sam Smith", addr="sam.smith@gmail.com"), D(5)), "none")

check("(ACRONYM) in the sender's name", who([J(20, "SLN Institute", "Test Engineer", 10)], M("We've received your resume", name="Some Long Name (SLN)", addr="x@applytojob.com"), D(9), "Applied"), 20)
check("employer only named in the text", who([J(21, "Thorne Tomas", "Mechanical Engineer", 10)], M("Thank you for your application", "Thorne Tomas thanks you.", addr="tt@myworkday.com"), D(9), "Applied"), 21)
check("hyphenated employer, joined before the @", who([J(22, "Curtin-Right", "Test Engineer", 10)], M("Application Status Update", addr="curtinright@myworkday.com"), D(9)), 22)

# types
R = ce.rule_classify
check("withdrawal", R("Confirmation of withdrawal: Test Engineer at Acme", "Thank you for your interest"), "Withdrawn")
check("incomplete", R("Your Acme job application is incomplete!", "Thank you for your interest"), "Incomplete")
check("accommodation form", R("Req ID: 54321 - Multi-Stage Application Reasonable Accommodations", "interview availability"), "Form request")
check("'if selected, we'll interview' is a confirmation", R("Your recent job application", "Thank you for applying. If you are selected, a recruiter will schedule an interview with you."), "Applied")
check("'unfortunately we can't reply to everyone' is a confirmation", R("Thank you", "Thank you for applying. Unfortunately, we are unable to respond to every applicant."), "Applied")
check("rejection", R("Your application", "Thank you for applying. Unfortunately, we have decided to move forward with other candidates."), "Rejected")
check("doesn't meet the qualifications", R("Status Update", "Thank you for your interest. Your application does not meet the basic qualifications."), "Rejected")
check("'chat with an employee' is marketing", R("Your recent job application", "Thank you for applying. We also invite you to chat with an Acme Employee."), "Applied")
check("phone interview = recruiter screen", R("Your phone interview at Acme", ""), "Screening")

# the whole run, with a fake Gmail
def mail(uid, days, frm, subject, body, refs=""):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = frm, "me@example.com", subject
    m["Date"] = (dt.datetime.now().astimezone() - dt.timedelta(days=days)).strftime("%a, %d %b %Y %H:%M:%S %z")
    m["Message-ID"] = f"<t{uid}@example.com>"
    if refs: m["References"] = refs
    m.set_content(body)
    return m.as_bytes()
HR = "Acme HR <pat@acmemedical.com>"
MAILS = {
    b"1": mail(1, 12, HR, "Phone Interview Request - Acme Medical", "Phone interview for the Quality Engineer II role?"),
    b"2": mail(2, 11, HR, "RE: Phone Interview Request - Acme Medical", "Thursday works for the phone interview.", "<t1@example.com>"),
    b"3": mail(3, 9, HR, "Acme would like to schedule a virtual interview for Quality Engineer II", "Please pick an interview time."),
    b"4": mail(4, 7, HR, "Reminder: your virtual interview for Quality Engineer II is tomorrow", "Interview details inside."),
    b"5": mail(5, 5, HR, "Next round: interview for Quality Engineer II", "Interview availability?"),
    b"6": mail(6, 3, HR, "An update", "Unfortunately, we are not moving forward.", "<t2@example.com>"),
    b"7": mail(7, 2, "acme@myworkday.com", "An update on your application", "Unfortunately, we are not moving forward."),
    b"8": mail(8, 2, HR, "About your application", "The team would like to hear more from you soon."),
    b"9": mail(9, 1, HR, "Thank you for applying to Acme Medical", "We received your application."),
}
class FakeIMAP:
    def select(self, *a, **k): return "OK", [b""]
    def logout(self): pass
    def uid(self, cmd, arg, *rest):
        if cmd == "search": return "OK", [b" ".join(MAILS)]
        return "OK", [(b"1 (UID " + u + b" BODY[] {1}", MAILS[u]) for u in arg.split(b",")]
asked = []
class FakeAI:
    model, reason, enabled, stop_after = "test", "", True, 99
    def __init__(self, s): pass
    def json(self, prompt, schema, system=""):
        if len(asked) >= FakeAI.stop_after: raise KeyboardInterrupt
        asked.append(prompt.split("Subject: ")[1].split("\n")[0])
        return {"about_my_job_application": True, "category": "Screening" if "phone" in prompt.lower() else "Interview" if "interview" in prompt.lower() else "Recruiter message",
                "company": "Acme Medical", "job_title": "", "needs_reply": False, "summary": "secret text"}
ce.load_accounts, ce.get_password, ce.connect, ce.AI = lambda: ["me@example.com"], lambda a: "x", lambda a, p: FakeIMAP(), FakeAI
tr = common.Tracker()
for j in acme[1:3]:
    tr.add({k: v for k, v in dict(j, last_update=j["date_applied"], link=f"https://example.com/{j['id']}").items() if k != "id"})
tr.save(); common.save_state({})
FakeAI.stop_after = 2
try:
    ce.PREVIEW = True; ce.main(); stopped = False
except KeyboardInterrupt:
    stopped = True
check("stopped partway", (stopped, len(asked)), (True, 2))
FakeAI.stop_after = 99
ce.CHANGES[:] = []; ce.main()
check("the next run doesn't ask again", (len(asked), len(set(asked))), (6, 6))
check("clear emails never reach the AI", [s for s in asked if s.startswith(("An update", "Thank you"))], [])
check("no email text is kept", "secret" in ce.AI_ANSWERS.read_text() or "Thursday" in ce.AI_ANSWERS.read_text(), False)
n = len(asked)
ce.PREVIEW, ce.CHANGES[:] = False, []; ce.main()
check("a real run reuses the preview's answers", len(asked), n)
jobs = {j["title"]: j for j in common.Tracker().jobs}
qe, sim = jobs["Quality Engineer II"], jobs["Simulated Use Test Engineer 2"]
log = [l.split(" ", 1)[1].split(":")[0] for l in str(qe["email_log"]).splitlines()][::-1]
check("rounds, each counted once", log, 
      ["Recruiter screen", "Recruiter screen (again)", "Interview", "Interview (again)", "Interview 2", "Rejected"])
check("the reply's conversation decides", (qe["status"], sim["status"]), ("Rejected", "Applied"))
nr = [r for r in common.Tracker().wb["Needs Review"].iter_rows(min_row=2, values_only=True) if any(r)]
check("an unclear rejection asks, listing the jobs", [("Which job?" in str(r[6]) and "Simulated Use" in str(r[6])) for r in nr if r[3] == "An update on your application"], [True])
check("a plain confirmation doesn't ask", [r[3] for r in nr if "Thank you" in str(r[3])], [])

print("ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
