"""Check Email's preview: with a fake Gmail, a preview lists what would change in app/debug/email_preview.csv but
changes neither the workbook nor state.json; a real run with the same mail does change them. Also: a sender's
personal name ("Sam Smith") doesn't match a company on one word (Smith+Nephew)."""
import sys, os, json, csv, hashlib, types, datetime as dt
from email.message import EmailMessage
APP = sys.argv[1]; sys.path.insert(0, APP); os.chdir(APP)
import common, check_email as ce, email_match

ok = True
def check(label, got, want):
    global ok
    good = got == want
    ok &= good
    print(("PASS " if good else "FAIL ") + label + (f": {got}" if good else f": got {got}, want {want}"))

ACCT = "me@example.com"
WHEN = dt.datetime.now().strftime("%a, %d %b %Y %H:%M:%S -0500")

def mail(uid, frm, subject, body):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Date"] = frm, ACCT, subject, WHEN
    m["Message-ID"] = f"<test-{uid}@example.com>"
    m.set_content(body)
    return m.as_bytes()

MAILS = {
    b"1": mail(1, "Acme Robotics Careers <no-reply@acmerobotics.com>", "Your application to Acme Robotics",
               "Thank you for applying. Unfortunately, we have decided to move forward with other candidates."),
    b"2": mail(2, "Initech Talent <talent@initech.com>", "Thank you for your application",
               "We received your application for the Test Engineer position at Initech."),
}

class FakeIMAP:
    def select(self, box, readonly=True): return "OK", [b""]
    def logout(self): pass
    def uid(self, cmd, arg, *rest):
        if cmd == "search":
            return "OK", [b" ".join(MAILS)]
        uids = arg.split(b",")
        return "OK", [(b"1 (UID " + u + b" BODY[] {1}", MAILS[u]) for u in uids if u in MAILS]

ce.load_accounts = lambda: [ACCT]
ce.get_password = lambda a: "test"
ce.connect = lambda a, pw: FakeIMAP()
ce.AI = lambda s: types.SimpleNamespace(enabled=False, reason="test", model="")

tr = common.Tracker()
tr.add({"company": "Acme Robotics", "title": "Design Engineer", "applied": "Yes", "status": "Applied",
        "date_applied": dt.date.today(), "last_update": dt.date.today(), "link": "https://example.com/acme/1"})
tr.save()
common.save_state({"seen": {}, "last_run": {}})

digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
wb_before, state_before = digest(common.WB_PATH), digest(common.STATE_PATH)
statuses = lambda: {j.get("company"): j.get("status") for j in common.Tracker().jobs}

ce.PREVIEW, ce.CHANGES[:] = True, []
ce.main()
check("preview leaves the workbook unchanged", digest(common.WB_PATH), wb_before)
check("preview leaves state.json unchanged", digest(common.STATE_PATH), state_before)
check("Acme still Applied after preview", statuses().get("Acme Robotics"), "Applied")
rows = list(csv.reader(open(ce.PREVIEW_CSV, encoding="utf-8-sig")))
check("preview file has the header", rows[0] if rows else None, ce.PREVIEW_COLS)
whats = " | ".join(r[8] for r in rows[1:])
check("preview lists the rejection", "Applied -> Rejected" in whats, True)
check("preview lists the new job", "New job added" in whats, True)

ce.PREVIEW, ce.CHANGES[:] = False, []
ce.main()
after = statuses()
check("real run marks Acme Rejected", after.get("Acme Robotics"), "Rejected")
check("real run adds Initech", "Initech" in after, True)
check("real run saves state.json", bool(json.loads(common.STATE_PATH.read_text()).get("last_run")), True)

# a person's name must not match a company on one word
jobs = [{"company": "Smith+Nephew", "title": "R&D Engineer", "status": "Applied", "applied": "Yes"}]
match_job = lambda jobs, m, cls: email_match.match(jobs, m, cls["company"], dt.date.today(), "Interview").job
cls = {"company": ""}
person = {"subject": "Quick question", "body": "Are you free to talk this week?", "from_name": "Sam Smith",
          "from_addr": "sam.smith@gmail.com"}
check("'Sam Smith' doesn't match Smith+Nephew", match_job(jobs, person, cls), None)
company = dict(person, from_name="Smith+Nephew Careers", from_addr="careers@smith-nephew.com")
check("'Smith+Nephew Careers' still matches", (match_job(jobs, company, cls) or {}).get("company"), "Smith+Nephew")
domain = dict(person, from_name="Recruiting Team", from_addr="jobs@smith-nephew.com")
check("a smith-nephew.com address still matches", (match_job(jobs, domain, cls) or {}).get("company"), "Smith+Nephew")

print("ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
