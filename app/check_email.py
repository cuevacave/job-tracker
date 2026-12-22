"""Check Email: reads your Gmail accounts (read-only) and updates the tracker."""
from __future__ import annotations

import csv
import datetime as dt
import email
import imaplib
import json
import os
import re
import sys
import time
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote

import email_match
import email_review
import perks
import scoring
from common import (ACCOUNTS_PATH, AI, CLOSED, EMAIL_LOCK, SCAN_LOCK, Tracker, add_log, job_ref, load_state, lock_running, num,
                    save_state, status_rank, to_date, today, yes)
from email_match import norm  # noqa: F401

KEYRING_SERVICE = "JobTracker-Gmail"

# Preview (--preview or --dry-run): runs every step as usual but saves nothing (no tracker, no state), and lists
# what a real run would change in app/debug/email_preview.csv. Gmail is read-only either way.
PREVIEW = any(a in ("--preview", "--dry-run") for a in sys.argv[1:])


def since_arg(argv):
    """--since DATE: look back to that date once (2026-08-01, 8/1, 8/1/2026 or Aug 1), for applications from before
    the tracker. Emails already read are skipped as usual."""
    if "--since" not in argv or argv.index("--since") + 1 >= len(argv):
        return None
    v = argv[argv.index("--since") + 1].strip()
    t = dt.date.today()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%b %d %Y", "%B %d %Y"):
        try:
            return dt.datetime.strptime(v.replace(",", ""), fmt).date()
        except ValueError:
            pass
    for fmt in ("%m/%d", "%b %d", "%B %d"):
        try:
            d = dt.datetime.strptime(v.replace(",", "") + f" {t.year}", fmt + " %Y").date()
            return d if d <= t else d.replace(year=t.year - 1)
        except ValueError:
            pass
    sys.exit(f"  Couldn't read the date '{v}'. Try it like 2026-08-01.")


SINCE = since_arg(sys.argv[1:])
PREVIEW_CSV = Path(__file__).resolve().parent / "debug" / "email_preview.csv"
PREVIEW_COLS = ["Date", "Account", "From", "Subject", "Category", "Job ID", "Company", "Title", "What would change",
                "Gmail link", "Why this job", "Read by"]
# The AI's answer for each email, kept as it goes (never the email's text), so a run that was stopped doesn't ask it
# all over again, and a real run reuses the preview's answers.
AI_ANSWERS = Path(__file__).resolve().parent / "email_ai.jsonl"
KEEP_DAYS = 200
CHANGES: list = []  # one row per change this run (or would) make, in PREVIEW_COLS order


def record(when_date, acct, frm, subject, cat, job, what, link="", why="", by=""):
    job = job or {}
    CHANGES.append([str(when_date), acct, frm, (subject or "")[:200], cat, job.get("id") or "",
                    job.get("company") or "", job.get("title") or "", what, link, why, by])

# ------------------------------------------------------------------ filters
ATS_DOMAINS = ["greenhouse", "lever.co", "hire.lever", "myworkday", "workday", "icims", "smartrecruiters",
               "ashbyhq", "jobvite", "taleo", "bamboohr", "successfactors", "breezy", "workable",
               "recruitee", "jazzhr", "applytojob", "paylocity", "ultipro", "ukg", "adp", "dayforce",
               "oraclecloud", "rippling", "pinpointhq", "teamtailor", "gem.com", "goodtime", "calendly",
               "hirevue", "codesignal", "hackerrank", "karat", "talentlyft", "eightfold", "phenom",
               "avature", "brassring", "indeedemail", "indeed.com", "linkedin.com", "joinhandshake",
               "ziprecruiter", "wellfound", "glassdoor", "dice.com", "usajobs", "ns2cloud", "vssend",
               "predictiveindex", "workflow.mail"]
SUBJECT_HINTS = re.compile(
    r"applica|applying|applied|interview|candida|position|role\b|opportunit|recruit|talent|career|"
    r"hiring|offer|assessment|unfortunately|next steps|your (resume|profile)|thank you for your interest|"
    r"phone screen|schedule|availability|coding challenge|take[- ]home|follow[- ]up", re.I)
ALERT_PATTERNS = re.compile(
    r"job alert|jobs? (you may|for you|matching|recommended)|new jobs?|recommended jobs?|jobs? near|"
    r"is hiring|are hiring|top job picks|jobs that match|similar jobs|people also viewed|"
    r"jobalerts|jobs-noreply@linkedin|alert@indeed|newsletter|webinar|your weekly|digest|"
    r"profile views?|who viewed|invitation to connect|connect with|promoted|sale|% off|unsubscribe",
    re.I)

# Checked against the subject only, before RULES
SUBJECT_RULES = [
    ("Withdrawn", r"(confirm\w*|notice) of (your )?withdrawal|application (has been |was |is )?withdrawn|"
                  r"withdrawal (confirm\w*|of your application)|you('ve| have) withdrawn"),
    ("Incomplete", r"application (is|was) (still )?(incomplete|not complete|unfinished)|(finish|complete) your [\w ]{0,25}application|"
                   r"incomplete (job )?application"),
    ("Form request", r"reasonable accommodation|\bCOI\b|conflict of interest|(disclosure|consent|information|request) forms?\b"),
]
RULES = [  # (category, regex) checked in order
    ("Offer", r"pleased to (offer|extend)|extend (you )?an offer|offer letter|job offer|formal offer|verbal offer"),
    ("Rejected", r"unfortunately|not (to )?(be )?moving forward|move forward with other|decided to (pursue|proceed with) other|"
                 r"other candidates|not been selected|were not selected|won't be moving|will not be moving|"
                 r"position has (been|now been) filled|regret to inform|decided not to proceed|not a match at this time|"
                 r"unable to (move|advance|progress) (you|your application)|not (move|advance|progress|proceed) (you|your application)|"
                 r"(does|do) not meet the (basic|minimum|required|necessary) (qualification|requirement)|"
                 r"no longer under consideration|not able to offer you|pursue other applicants|closed the position"),
    ("Assessment", r"assessment|coding challenge|hackerrank|codesignal|take[- ]home|online test|skills test|"
                   r"case study|exercise to complete|questionnaire to complete|hirevue|video interview link|karat"),
    ("Screening", r"phone (screen|interview)|recruiter (interview|conversation)|recruiter (call|screen)|initial (call|conversation|screen|chat)|introductory call|"
                  r"quick call|brief call|screening call"),
    ("Interview", r"invit\w* you to (an? |the )?(interview|meet|speak|chat(?! with (an? )?[\w ]{0,20}employee)|a call)|schedule (an?|your|the|some) "
                  r"(interview|call|time|conversation)|interview (with|on|at|is scheduled|confirm\w*|invit\w*|request|"
                  r"details|availability)|your availability|calendly\.com|next round|on-?site interview|"
                  r"like to (meet|speak|talk|chat) with you|love to (meet|speak|talk|chat)|move you forward to"),
    ("Applied", r"thank(s| you) for (applying|your application|your interest)|application (has been )?(received|submitted)|"
                r"received your application|we('ve| have) received|successfully (applied|submitted)|application confirmation|"
                r"your application (to|for)|you applied|application was sent"),
    ("Recruiter message", r"came across your (profile|resume|background)|opportunity (that|you) (might|may)|"
                          r"open to (a quick chat|new opportunities|hearing|exploring)|reaching out (about|regarding|with) "
                          r"(a|an) (new )?(role|position|opportunity)|your background (looks|seems|is a)"),
]
RULES = [(c, re.compile(p, re.I)) for c, p in RULES]
SUBJECT_RULES = [(c, re.compile(p, re.I)) for c, p in SUBJECT_RULES]
# "If you're selected, we'll schedule an interview" in a confirmation is not an interview
IFFY = re.compile(r"\b(if|should (you|your|we|there)|in the event|may|might|could|as well as|whether)\b", re.I)
NO_REPLIES = re.compile(r"unfortunately,?[^.]{0,60}(unable|not able|can(no|')t|cannot)[^.]{0,30}(respond|reply|contact|provide|answer)", re.I)
SOFT_NO = re.compile(r"however|regret|although|other (applicants|candidates)|pursue|highly competitive|at this time|"
                     r"no longer|not (be )?(able|selected|proceed)|position (has|was)", re.I)
STATUS_OF = {"Applied": "Applied", "Screening": "Screening", "Interview": "Interview", "Assessment": "Assessment",
             "Rejected": "Rejected", "Offer": "Offer", "Withdrawn": "Withdrawn"}

AI_SCHEMA = {
    "type": "object",
    "properties": {
        "about_my_job_application": {"type": "boolean"},
        "category": {"type": "string", "enum": ["Applied", "Screening", "Interview", "Assessment", "Rejected",
                                                "Offer", "Recruiter message", "Job alert or marketing", "Other"]},
        "company": {"type": "string"},
        "job_title": {"type": "string"},
        "interview_time": {"type": "string"},
        "needs_reply": {"type": "boolean"},
        "summary": {"type": "string"},
    },
    "required": ["about_my_job_application", "category", "company", "job_title", "needs_reply", "summary"],
}
AI_SYSTEM = ("You sort a job seeker's emails. 'Applied' = confirmation that an application was received. "
             "'Screening' = recruiter/phone screen request. 'Interview' = interview invite or scheduling. "
             "'Assessment' = test, coding challenge or questionnaire to complete. 'Rejected' = they are not moving "
             "forward (often polite and indirect). 'Offer' = job offer. 'Recruiter message' = a recruiter reaching "
             "out or replying that doesn't fit the others. 'Job alert or marketing' = job recommendations, newsletters, "
             "ads. company = the hiring company (not the ATS like Greenhouse/Workday/LinkedIn). interview_time = "
             "date/time if one is proposed or confirmed, else empty.")

# ------------------------------------------------------------------ email parsing
def dec(v) -> str:
    try:
        return re.sub(r"\s+", " ", str(make_header(decode_header(v or "")))).strip()
    except Exception:
        return str(v or "")


def body_text(msg) -> str:
    plain, html = [], []
    for part in msg.walk() if msg.is_multipart() else [msg]:
        ctype = part.get_content_type()
        if part.get_filename():
            continue
        try:
            payload = part.get_payload(decode=True)
            if payload is None:
                continue
            txt = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        except Exception:
            continue
        if ctype == "text/plain":
            plain.append(txt)
        elif ctype == "text/html":
            html.append(txt)
    if plain and len(" ".join(plain).strip()) > 40:
        text = "\n".join(plain)
    elif html:
        from extract import html_to_text
        text = html_to_text("\n".join(html))
    else:
        text = "\n".join(plain)
    # drop quoted replies
    text = re.split(r"\n\s*On .{5,80} wrote:\s*\n|\n-{2,}\s*Original Message", text)[0]
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def gmail_link(account, msgid):
    mid = msgid.strip("<>")
    return f"https://mail.google.com/mail/u/{account}/#search/rfc822msgid%3A{quote(mid)}"


# ------------------------------------------------------------------ classification
def rule_classify(subject, body):
    for cat, rx in SUBJECT_RULES:
        if rx.search(subject):
            return cat
    sentences = [x for x in re.split(r"(?<=[.!?])\s+|\n+", body[:4000]) if x.strip()]
    for cat, rx in RULES:
        if rx.search(subject):
            return cat
        for x in sentences:
            mm = rx.search(x)
            if not mm:
                continue
            if cat == "Rejected" and (re.search(r"\bif\b", x[:mm.start()], re.I) or NO_REPLIES.search(x)):
                continue
            if cat in ("Interview", "Screening", "Assessment", "Offer") and IFFY.search(x):
                continue
            return cat
    return None


def clear_enough(rule, m) -> bool:
    """Emails the rules read reliably, so the AI isn't needed: plain rejections, confirmations, withdrawals."""
    if rule in ("Rejected", "Withdrawn", "Incomplete", "Form request"):
        return True
    return rule == "Applied" and not SOFT_NO.search(m["body"][:4000])


def load_answers() -> dict:
    out = {}
    try:
        for line in AI_ANSWERS.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
                out[(r["id"], r["model"])] = r
            except (ValueError, KeyError):
                pass  # a line cut short by a crash
    except OSError:
        pass
    return out


def trim_answers():
    """Forget answers about old emails."""
    cutoff = (today() - dt.timedelta(days=KEEP_DAYS)).isoformat()
    rows = load_answers()
    keep = [r for r in rows.values() if str(r.get("date")) >= cutoff]
    if len(keep) < len(rows):
        tmp = AI_ANSWERS.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(r) + "\n" for r in keep), encoding="utf-8")
        tmp.replace(AI_ANSWERS)


def ask_ai(m, ai, answers):
    """The AI's reading of one email: from the saved answers, or asked now and saved at once."""
    key = (m.get("msgid"), ai.model)
    if answers is not None and key in answers:
        return answers[key]["out"]
    if not ai.enabled:
        return None
    out = ai.json(f"From: {m['from_name']} <{m['from_addr']}>\nSubject: {m['subject']}\n\n{m['body'][:5000]}",
                  AI_SCHEMA, AI_SYSTEM)
    if out and answers is not None and m.get("msgid"):
        row = {"id": m["msgid"], "model": ai.model, "date": str(m.get("date") or today()),
               "out": {k: v for k, v in out.items() if k != "summary"}}
        answers[key] = row
        with open(AI_ANSWERS, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    return out


def classify(m, ai, answers=None):
    """m: dict(subject, body, from_name, from_addr). Returns dict(category, company, title, when, needs_reply, ai)."""
    rule = rule_classify(m["subject"], m["body"])
    res = {"category": rule, "company": "", "title": "", "when": "", "needs_reply": False, "ai": False}
    if ai and not clear_enough(rule, m) and getattr(ai, "wanted", ai.enabled):
        out = ask_ai(m, ai, answers)
        if out:
            cat = out.get("category")
            if not out.get("about_my_job_application") and cat not in ("Recruiter message",):
                cat = None if cat != "Job alert or marketing" else "Alert"
            if cat in ("Other",):
                cat = None
            if cat is None and rule == "Offer":
                cat = rule
            res.update(category=cat, company=out.get("company") or "", title=out.get("job_title") or "",
                       when=out.get("interview_time") or "", needs_reply=bool(out.get("needs_reply")), ai=True)
    if not res["company"]:
        res["company"] = guess_company(m)
    return res


def guess_company(m):
    subj, body, name = m["subject"], m["body"][:1500], m["from_name"]
    pats = [r"(?:applying|application|interest) (?:to|at|with) ([A-Z][\w&.\- ]{1,40}?)(?:[!.,:]| for| -|$)",
            r"^(?:Your application|Thank you for applying)[^|:\-]*[|:\-–]\s*([A-Z][\w&.\- ]{1,40})$",
            r"([A-Z][\w&.\- ]{1,40}?) (?:Hiring|Recruiting|Talent|Careers|People) Team",
            r"at ([A-Z][\w&.\-]+(?: [A-Z][\w&.\-]+){0,3})(?: and| has|,|\.)"]
    for src in (subj, name, body):
        for p in pats:
            mm = re.search(p, src or "", re.M)
            if mm:
                return mm.group(1).strip(" -")
    dom = m["from_addr"].split("@")[-1].lower()
    if not any(a in dom for a in ATS_DOMAINS + ["gmail", "outlook", "yahoo", "icloud", "hotmail"]):
        parts = dom.split(".")
        return parts[-2].title() if len(parts) >= 2 else ""
    elif not re.search(r"gmail|outlook|yahoo|icloud|hotmail", dom):
        # Workday and the like send for many employers: use the sender's name ("Acme Laboratory <...ns2cloud.com>"),
        # or the part before the @ (acme@myworkday.com), never the service itself
        clean = re.sub(r"\b(workday|notifications?|careers?|talent( acquisition)?|hiring|recruit\w*|human resources|hr|"
                       r"team|people (operations|services)|no.?reply|jobs|successfactors|system)\b|[.|,-]+$", " ", name, flags=re.I)
        clean = re.sub(r"\s+", " ", clean).strip(" -.,@")
        if clean and "@" not in name and not re.search(r"\b(from|at|via|the)\b", clean, re.I) and len(clean) > 2:
            return clean if m.get("shared_sender") else ""
        local = m["from_addr"].split("@")[0]
        if "myworkday" in dom and re.fullmatch(r"[a-z]{4,}", local):
            return local.title()
    return ""


# ------------------------------------------------------------------ interview rounds
FINAL = re.compile(r"\bfinal[- ](round|interview|stage)|last round", re.I)
NEW_ROUND = re.compile(r"would like to schedule|next round|(second|third|2nd|3rd)[- ](round|interview)|invit(e|ation) (you )?(to|for)", re.I)
ROUND_LINE = re.compile(r"^(\d{4}-\d\d-\d\d) (Recruiter screen|Interview(?: \d+)?|Final interview|Offer)(?: \(again\))?:", re.M)
SAME_ROUND_DAYS = 10


def round_label(job, cat, m, when_date):
    """(label, new?) for a screen, interview or offer. Reminders and replies about the same round aren't new."""
    kind = {"Screening": "Recruiter screen", "Interview": "Interview", "Offer": "Offer"}.get(cat)
    if not kind:
        return cat, True
    if kind == "Interview" and FINAL.search(m["subject"] + "\n" + m["body"][:2000]):
        kind = "Final interview"
    past = [(dt.date.fromisoformat(d), label) for d, label in ROUND_LINE.findall(str(job.get("email_log") or ""))]
    mine = sorted((d, label) for d, label in past if label.split(" ")[0] == kind.split(" ")[0])
    if mine:
        last_day, last_label = mine[-1]
        started = {label: min(d for d, x in mine if x == label) for _, label in mine}
        fresh = NEW_ROUND.search(m["subject"]) and when_date > started[last_label] + dt.timedelta(days=1)
        if kind != "Interview" or (abs((when_date - last_day).days) <= SAME_ROUND_DAYS and not fresh):
            return last_label, False
        n = max(int((re.search(r"\d+", label) or [1])[0]) for _, label in mine)
        return f"Interview {n + 1}", True
    return kind, True


# ------------------------------------------------------------------ apply changes
def apply_update(job, cat, cls, m, when_date):
    """Move status forward only. Returns a description of what changed."""
    changes = []
    new_status = STATUS_OF.get(cat)
    cur = job.get("status") or "Saved"
    if new_status and status_rank(new_status) > status_rank(cur):
        job["status"] = new_status
        changes.append(f"Status {cur} -> {new_status}")
    if cat in STATUS_OF and job.get("applied") != "Yes":
        job["applied"] = "Yes"
        changes.append("Applied? -> Yes")
    if cat in STATUS_OF and not job.get("date_applied"):
        job["date_applied"] = when_date
    na = None
    if cat in ("Interview", "Screening"):
        na = f"{'Screen' if cat == 'Screening' else 'Interview'}: {cls['when']}" if cls.get("when") else "Reply to schedule interview"
    elif cat == "Assessment":
        na = "Complete assessment"
    elif cat == "Offer":
        na = "Review offer"
    elif cat == "Recruiter message" or (cls.get("needs_reply") and cat not in ("Rejected", "Applied")):
        na = f"Reply to {m['from_name'] or m['from_addr']}"
    elif cat == "Rejected":
        na = ""
    elif cat == "Withdrawn":
        na = ""
    elif cat == "Incomplete":
        na = f"Finish the application (email from {when_date:%b} {when_date.day})"
    elif cat == "Form request" and not job.get("next_action"):
        na = "Check your email: they asked for a form"
    elif cat == "Applied" and str(job.get("next_action") or "").startswith("Finish the application"):
        na = ""
    label, new_round = round_label(job, cat, m, when_date)
    if not new_round:
        na = None  # a reminder: the Next Action is already set (or you've dealt with it)
    if na is not None and na != (job.get("next_action") or ""):
        job["next_action"] = na or None
        if na:
            changes.append(f"Next Action: {na}")
    if cat in ("Recruiter message", "Screening", "Interview") and not job.get("contact") \
            and not re.search(r"no.?reply|notifications?@", m["from_addr"], re.I):
        job["contact"] = f"{m['from_name']} <{m['from_addr']}>".strip()
    last = to_date(job.get("last_update"))
    if not isinstance(last, dt.date) or when_date >= last:
        job["last_update"] = when_date
    if cat in ("Screening", "Interview", "Offer"):
        changes.append(f"{label}, {when_date:%b} {when_date.day}" if new_round else f"Same round ({label})")
    line = f"{when_date:%Y-%m-%d} {label}{'' if new_round else ' (again)'}: {m['subject'][:90]}"
    old = str(job.get("email_log") or "")
    if line not in old:
        job["email_log"] = (line + ("\n" + old if old else ""))[:3000]
    return "; ".join(changes) or "Logged (no status change)"


AUTO_ADDED = "Auto-added from an application confirmation email."


def fix_titles(jobs) -> list:
    """Applications added from a confirmation email without a title, or with a piece of its text as one: take the
    title from the subjects of their emails, where there is one. Returns the jobs changed."""
    out = []
    for j in jobs:
        old = str(j.get("title") or "")
        if not str(j.get("notes") or "").startswith(AUTO_ADDED):
            continue
        title, number = email_match.clean_title(old)
        company = str(j.get("company") or "")
        if not email_match.ROLE.search(title):
            subjects = [re.sub(r"^\d{4}-\d\d-\d\d [^:]*: ", "", x) for x in str(j.get("email_log") or "").splitlines()]
            title = next((t for x in reversed(subjects) if (t := email_match.title_in(x, "", company))), "")
        if number and not job_ref(j.get("link"), j.get("description")):
            j["description"] = "\n".join(x for x in (str(j.get("description") or ""), f"Job ID: {number}") if x)
        if title != old:
            j["title"] = title or None
            out.append(j)
    return out


# ------------------------------------------------------------------ IMAP
def connect(addr, pw):
    im = imaplib.IMAP4_SSL("imap.gmail.com", 993)
    im.login(addr, pw)
    return im


def select_all_mail(im):
    for box in ('"[Gmail]/All Mail"', '"[Google Mail]/All Mail"', "INBOX"):
        typ, _ = im.select(box, readonly=True)
        if typ == "OK":
            return box
    raise RuntimeError("couldn't open the mailbox")


def fetch_headers(im, uids):
    out = {}
    for i in range(0, len(uids), 250):
        chunk = b",".join(uids[i:i + 250])
        typ, data = im.uid("fetch", chunk, "(BODY.PEEK[HEADER.FIELDS (FROM TO SUBJECT DATE MESSAGE-ID IN-REPLY-TO REFERENCES)])")
        if typ != "OK":
            continue
        for item in data:
            if not isinstance(item, tuple):
                continue
            mm = re.search(rb"UID (\d+)", item[0])
            if mm:
                out[mm.group(1)] = email.message_from_bytes(item[1])
    return out


def fetch_body(im, uid):
    typ, data = im.uid("fetch", uid, "(BODY.PEEK[])")
    for item in data or []:
        if isinstance(item, tuple):
            return email.message_from_bytes(item[1])
    return None


# ------------------------------------------------------------------ phone capture
def handle_phone_link(tr, ai, m, acct, when_date, results):
    from extract import Blocked, extract
    urls = re.findall(r"https?://[^\s<>\"')\]]+", m["subject"] + "\n" + m["body"])
    urls = [u.rstrip(".,") for u in urls if not re.search(r"mail\.google|apple\.com/|icloud\.com", u)]
    applied = "applied" in m["subject"].lower()
    for u in dict.fromkeys(urls):
        if tr.find_by_link(u):
            continue
        print(f"  Phone link: {u[:80]}")
        if PREVIEW:  # don't open the link: just say it would be added
            tr.add({"link": u, "company": "(open link)", "applied": "No", "status": "Saved"})  # so a repeat isn't counted twice
            record(when_date, acct, "you (phone)", m["subject"], "Phone link", None,
                   f"Would add a job from {u}" + (" and mark it Applied" if applied else ""))
            results["added"] += 1
            continue
        try:
            d = extract(u, ai)
            note = "Added from phone"
        except Blocked as e:
            d, note = {"link": u}, f"Added from phone. {e}; open the link and fill in the details"
        except Exception as e:
            d, note = {"link": u}, f"Added from phone. Couldn't open link ({type(e).__name__})"
        job = {k: d.get(k) for k in ("company", "title", "location", "work_mode", "pay_min", "pay_max", "pay_unit",
                                     "emp_type", "posted", "deadline", "description", "source", "link")}
        job["link"] = job.get("link") or u
        job["company"] = job.get("company") or "(open link)"
        job.update({"date_added": when_date, "last_update": when_date, "notes": note})
        perks.enrich(job, ai)
        if applied:
            job.update({"applied": "Yes", "status": "Applied", "date_applied": when_date,
                        "next_action": "Add resume version"})
        else:
            job.update({"applied": "No", "status": "Saved"})
        job["fit_score"], job["fit_notes"] = scoring.fit(job, tr.s, ai)
        tr.add(job)
        add_log(tr.wb, "Activity Log", [when_date, acct, "you (phone)", m["subject"][:200], "Phone link",
                                        job["id"], job["company"], f"Added {job.get('title') or u}"])
        record(when_date, acct, "you (phone)", m["subject"], "Phone link", job, f"Added {job.get('title') or u}")
        results["added"] += 1


# ------------------------------------------------------------------ main
def load_accounts():
    if not ACCOUNTS_PATH.exists():
        return []
    return json.loads(ACCOUNTS_PATH.read_text()).get("accounts", [])


def get_password(addr):
    import keyring
    return keyring.get_password(KEYRING_SERVICE, addr)


def read_message(s, ai, acct, my_addrs, msg_hdr, im, uid, state, answers, convo=()):
    """Read one email (no tracker changes). Returns what's needed to apply it later, or None if it isn't
    about a job. convo: message ids of conversations known to be about a job, so a reply titled just 'Update' is read too."""
    subject = dec(msg_hdr.get("Subject"))
    from_name, from_addr = parseaddr(dec(msg_hdr.get("From")))
    from_addr = from_addr.lower()
    msgid = (msg_hdr.get("Message-ID") or f"{acct}-{uid.decode()}").strip()
    if msgid in state["seen"]:
        return None
    try:
        when = parsedate_to_datetime(msg_hdr.get("Date"))
        when = when.astimezone() if when.tzinfo else when
        when_date, order = when.date(), when.replace(tzinfo=None)
    except Exception:
        when_date = today()
        order = dt.datetime.combine(when_date, dt.time())
    m = {"subject": subject, "body": "", "from_name": from_name, "from_addr": from_addr, "msgid": msgid,
         "date": when_date, "order": order, "acct": acct, "mine": False, "cls": None,
         "refs": re.findall(r"<[^<>\s]+>", f"{msg_hdr.get('In-Reply-To') or ''} {msg_hdr.get('References') or ''}"),
         "shared_sender": any(a in from_addr.split("@")[-1] for a in ATS_DOMAINS)}

    kw = str(s.get("phone_keyword") or "job").lower()
    if from_addr in my_addrs:
        state["seen"][msgid] = str(when_date)
        if not (kw and re.search(rf"\b{re.escape(kw)}\b", subject.lower())):
            return None
        full = fetch_body(im, uid)
        m.update(body=body_text(full) if full else "", from_name="", mine=True)
        return m

    is_ats = any(a in from_addr for a in ATS_DOMAINS)
    if ALERT_PATTERNS.search(subject) or ALERT_PATTERNS.search(from_addr):
        if not RULES[1][1].search(subject):  # still let "unfortunately..." through
            return None
    if not (is_ats or SUBJECT_HINTS.search(subject) or any(x in convo for x in m["refs"])):
        return None

    full = fetch_body(im, uid)
    if full is None:
        return None
    m["body"] = body_text(full)
    m["cls"] = classify(m, ai, answers)
    state["seen"][msgid] = str(when_date)
    return None if m["cls"]["category"] in (None, "Alert") else m


def match_all(jobs, mails, threads, senders=None):
    """Match every email to a job, sharing what's known within a conversation. threads: {message id: job id} from
    earlier runs and your answers; senders: {recruiter's address: job id} from your answers. Sets m['match']."""
    root = {}

    def find(x):
        root.setdefault(x, x)
        while root[x] != x:
            x = root[x]
        return x
    for m in mails:
        for r in m["refs"]:
            root[find(r)] = find(m["msgid"])
    by_id = {str(j.get("id")): j for j in jobs}
    known: dict = {}  # conversation -> ids of the jobs its emails clearly name
    for mid, jid in threads.items():
        if mid in root and str(jid) in by_id:
            known.setdefault(find(mid), set()).add(str(jid))
    for m in mails:
        c = m["cls"]
        m["match"] = email_match.match(jobs, m, c.get("company"), m["date"], c["category"], c.get("title"))
        if m["match"].job and m["match"].why.startswith(("requisition", "job title", "a very similar")):
            known.setdefault(find(m["msgid"]), set()).add(str(m["match"].job.get("id")))
    for m in mails:
        m["convo"] = find(m["msgid"])
        x, ids = m["match"], known.get(m["convo"], set())
        if len(ids) == 1 and not x.why.startswith(("requisition", "job title in the subject")):
            job = by_id[next(iter(ids))]
            if x.job is not job:
                m["match"] = email_match._found(job, "same conversation as another email about it")
        elif (senders or {}).get(email_review.sender_key(m["from_addr"], m["from_name"])) in by_id \
                and not x.why.startswith(("requisition", "job title")):
            job = by_id[senders[email_review.sender_key(m["from_addr"], m["from_name"])]]
            if job.get("status") not in CLOSED and x.job is not job:
                m["match"] = email_match._found(job, "a recruiter you matched to this job before")


def apply_message(tr, m, results, threads):
    """Update the tracker from one email that match_all has matched."""
    s, cls, cat, x = tr.s, m["cls"], m["cls"]["category"], m["match"]
    if x.kind == "several" and cat in ("Screening", "Interview", "Assessment", "Offer"):
        # not a job that already said no; and if you're interviewing for just one of them, it's that one
        live = [j for j in x.options if j.get("status") not in CLOSED]
        busy = [j for j in live if j.get("status") in ("Screening", "Interview", "Assessment")]
        one = live if len(live) == 1 else busy if len(busy) == 1 and not NEW_ROUND.search(m["subject"]) else []
        if one:
            x = email_match.Match("job", one[0], "the only one still open" if one is live else
                                  "the only one there you're interviewing for")
    acct, when_date, subject = m["acct"], m["date"], m["subject"]
    frm = f"{m['from_name']} <{m['from_addr']}>"
    by = "AI" if cls.get("ai") else "rules"
    link = m["link"] = gmail_link(acct, m["msgid"])
    results["emails"] += 1
    board = results.get("board") if not PREVIEW else None
    company = (cls.get("company") or "").strip()
    fits = "; ".join(f"#{j.get('id')} {j.get('title')}" for j in x.options[:6]) + ("; ..." if len(x.options) > 6 else "")
    tracked = (x.options[0].get("company") if x.options else "") or company

    def log(job_id, name, what):
        add_log(tr.wb, "Activity Log", [when_date, acct, frm, subject[:200], cat, job_id, name, what])

    def review(why, name, options=()):
        key = (m.get("convo"), cat)
        if key in results["asked"]:  # one question per conversation
            record(when_date, acct, frm, subject, cat, {"company": name},
                   "Logged (same conversation as one in Needs Review)", link, x.why, by)
            log(None, name, "Logged (same conversation as one in Needs Review)")
            return
        results["asked"].add(key)
        if board is not None:
            email_review.add(board, m, cat, "ask", options=options or x.options, why=why, company=name)
        add_log(tr.wb, "Needs Review", [when_date, acct, frm, subject[:200], cat, name, why, link, None])
        record(when_date, acct, frm, subject, cat, {"company": name}, f"Needs Review: {why}", link, x.why, by)
        results["review"] += 1

    if x.kind == "unapplied" and not email_match.is_applied(x.job) and cat not in ("Applied", "Recruiter message", "Incomplete"):
        j = x.job
        return review(f"Looks like #{j.get('id')} {j.get('title')}, but that isn't marked Applied. Did you apply to it?",
                      j.get("company"), [j])
    if x.job is not None:
        before = email_review.snap(x.job)
        what = apply_update(x.job, cat, cls, m, when_date)
        if board is not None and not what.startswith("Logged"):
            email_review.add(board, m, cat, "auto", job=x.job, why=x.why, what=what, before=before)
        if x.job.get("id") is not None:
            for mid in [m["msgid"], *m["refs"]]:
                threads[mid] = [x.job["id"], str(when_date)]
        log(x.job.get("id"), x.job.get("company"), what)
        record(when_date, acct, frm, subject, cat, x.job, what, link, x.why, by)
        results["updated"] += 1 if ("->" in what or "Next Action" in what) else 0
        print(f"  #{x.job.get('id')} {x.job.get('company')}: {cat}. {what}")
        return None

    if x.kind == "several":
        if cat == "Applied":  # they're on the tracker already: a plain confirmation changes nothing
            what = f"Logged (application received; could be {fits})"
            log(None, tracked, what)
            record(when_date, acct, frm, subject, cat, {"company": tracked}, what, link, x.why, by)
            return None
        return review(f"Which job? {x.why[:1].upper() + x.why[1:]}: {fits}", tracked)

    title = cls.get("title") or x.stated
    if cat == "Applied" and x.kind == "other" and (x.options or not title):
        what = "Logged (application received, but not for a job on your tracker around that date)"
        log(None, tracked, what)
        record(when_date, acct, frm, subject, cat, {"company": tracked}, what, link, x.why, by)
        return None
    if cat == "Applied" and yes(s.get("auto_add")) and company and len(company) < 60:
        title = title or email_match.title_in(subject, m["body"], company)
        if not title:
            tm = re.search(r"(?:for|position:?|role:?)\s+(?:the\s+)?([A-Z][\w/&,\-() ]{3,60}?)(?:\s+(?:position|role|at)\b|[.!\n]|$)",
                           subject + "\n" + m["body"][:800])
            title = tm.group(1).strip() if tm and email_match.ROLE.search(tm.group(1)) else ""
        title, number = email_match.clean_title(title)
        ref = email_match.ref_in(m) or number
        job = tr.add({"company": company, "title": title or None, "applied": "Yes", "status": "Applied",
                      "date_applied": when_date, "last_update": when_date, "source": "Email",
                      "next_action": "Add link / resume version",
                      "description": f"Job ID: {ref}" if ref else None,
                      "notes": AUTO_ADDED + (f" Requisition {ref}." if ref else ""),
                      "email_log": f"{when_date:%Y-%m-%d} Applied: {subject[:90]}"})
        what = "New job added from confirmation email"
        log(job["id"], company, what)
        record(when_date, acct, frm, subject, cat, job, what, link, "", by)
        results["added"] += 1
        print(f"  Added #{job['id']} {company} (from confirmation email)")
        return None
    if x.kind == "other":
        return review((f"It's about \"{x.stated}\", which isn't" if x.stated else "It doesn't fit any job")
                      + " on your tracker as applied to by then.", tracked)
    return review("Couldn't match this to a job in your tracker.", company)


def followups(tr, results):
    s = tr.s
    fu, gh = int(num(s.get("followup_days"), 10)), int(num(s.get("ghost_days"), 30))
    t = today()
    for j in tr.jobs:
        if j.get("status") != "Applied":
            continue
        ref = to_date(j.get("last_update") or j.get("date_applied"))
        if not isinstance(ref, dt.date):
            continue
        days = (t - ref).days
        if gh and days >= gh:
            j["status"], j["next_action"] = "Ghosted", None
            record(t, "", "", "", "Ghosted", j, f"Status Applied -> Ghosted ({days} days, no reply)")
            results["ghosted"] += 1
        elif fu and days >= fu and not j.get("next_action"):
            j["next_action"] = f"Follow up? ({days} days, no reply)"
            record(t, "", "", "", "Follow-up", j, f"Next Action: {j['next_action']}")
            results["followups"] += 1


def finish_preview(results):
    """Print what a real run would change, grouped, and write the full list to app/debug/email_preview.csv."""
    groups = [("Status changes and notes", lambda r: r[4] not in ("Ghosted", "Follow-up", "Phone link")
               and not r[8].startswith(("New job", "Needs Review"))),
              ("New jobs", lambda r: r[4] == "Phone link" or r[8].startswith("New job")),
              ("Needs Review (no matching job)", lambda r: r[8].startswith("Needs Review")),
              ("Marked Ghosted", lambda r: r[4] == "Ghosted"),
              ("Follow-ups suggested", lambda r: r[4] == "Follow-up")]
    for name, keep in groups:
        rows = [r for r in CHANGES if keep(r)]
        if not rows:
            continue
        print(f"\n  {name} ({len(rows)}):")
        for r in rows[:25]:
            job = f"#{r[5]} " if r[5] else ""
            print(f"   {r[0]}  {job}{(r[6] or '?')[:28]}: {r[8][:70]}")
        if len(rows) > 25:
            print(f"   ...and {len(rows) - 25} more (see the file below)")
    PREVIEW_CSV.parent.mkdir(exist_ok=True)
    with open(PREVIEW_CSV, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(PREVIEW_COLS)
        w.writerows(CHANGES)
    print("\n  " + "-" * 40)
    print(f"  Job emails found:     {results['emails']}")
    print(f"  Jobs that would change: {results['updated']}   be added: {results['added']}   "
          f"ask you which job (My Job Board > Emails): {results['review']}")
    print(f"  Would mark ghosted:   {results['ghosted']}   suggest follow-ups: {results['followups']}")
    print(f"\n  Full list: app/debug/{PREVIEW_CSV.name}")
    print("  Preview only. Nothing in your tracker or Gmail was changed.")


def wait_for_scan():
    """Take turns with the job scan: both use memory, and both save the workbook."""
    if lock_running(SCAN_LOCK):
        print("  A job scan is running. Check Email starts by itself when it's done (or close this window).", flush=True)
        while lock_running(SCAN_LOCK):
            time.sleep(5)
        print("  The scan is done.")


def main():
    if lock_running(EMAIL_LOCK):
        sys.exit("  Check Email is already running in another window.")
    EMAIL_LOCK.write_text(str(os.getpid()))
    try:
        wait_for_scan()
        run()
    finally:
        try:
            EMAIL_LOCK.unlink()
        except OSError:
            pass


def run():
    title = "CHECK EMAIL (PREVIEW)" if PREVIEW else "CHECK EMAIL"
    print("=" * 60 + f"\n  {title:<32}Job Tracker update {__import__('common').APP_VERSION}\n" + "=" * 60)
    if PREVIEW:
        print("  Preview: shows what Check Email would change. Nothing is saved.")
    accounts = load_accounts()
    if not accounts:
        sys.exit("  No Gmail accounts set up yet. Double-click 'Setup' first.")
    s = Tracker().s
    ai = AI(s)
    ai.REST = 0.4  # short rests between requests keep the Mac cooler
    ai.wanted = bool(ai.enabled or yes(s.get("use_ai")))  # answers saved by an earlier run still count
    answers = load_answers()
    print(f"  AI helper: {'on (' + ai.model + ')' if ai.enabled else 'off - ' + ai.reason}")
    state = load_state()
    state.setdefault("seen", {})
    state.setdefault("last_run", {})
    threads = state.setdefault("threads", {})  # message id -> [job id, date]: replies follow their conversation
    convo = set(threads)
    mails = []
    results = {"emails": 0, "updated": 0, "added": 0, "review": 0, "followups": 0, "ghosted": 0,
               "asked": set()}
    my_addrs = {a.lower() for a in accounts}

    for acct in accounts:
        pw = get_password(acct)
        if not pw:
            print(f"  No saved password for {acct}. Run Setup to add it.")
            continue
        last = state["last_run"].get(acct)
        since = (dt.date.fromisoformat(last) - dt.timedelta(days=2)) if last else \
            today() - dt.timedelta(days=int(num(s.get("lookback_days"), 60)))
        if SINCE:  # looking further back once: emails already read are skipped
            since = min(since, SINCE)
        print(f"\n  {acct}: checking mail since {since:%b %d}...")
        try:
            im = connect(acct, pw)
        except imaplib.IMAP4.error as e:
            print(f"  Couldn't log in ({e}). Check the app password by running Setup again.")
            continue
        except OSError as e:
            print(f"  Couldn't reach Gmail ({e}). Are you online?")
            continue
        try:
            select_all_mail(im)
            typ, data = im.uid("search", None, "SINCE", since.strftime("%d-%b-%Y"))
            uids = data[0].split() if typ == "OK" and data and data[0] else []
            headers = fetch_headers(im, uids)
            print(f"  {len(headers)} emails to scan.")
            for n, (uid, hdr) in enumerate(headers.items(), 1):
                try:
                    got = read_message(s, ai, acct, my_addrs, hdr, im, uid, state, answers, convo)
                    if got:
                        mails.append(got)
                        convo |= {got["msgid"], *got["refs"]}
                except Exception as e:  # one bad email shouldn't stop the run
                    print(f"  (skipped one email: {type(e).__name__})")
                if n % 50 == 0:
                    print(f"  ...{n}/{len(headers)}")
            state["last_run"][acct] = today().isoformat()
        finally:
            try:
                im.logout()
            except Exception:
                pass

    # Every email is read, so load the tracker now: reading can take minutes, and you may have used the board since
    tr = Tracker()
    mails.sort(key=lambda m: m["order"])
    for m in mails:
        if m["mine"]:
            handle_phone_link(tr, ai, m, m["acct"], m["date"], results)
    mails = [m for m in mails if not m["mine"]]
    named = fix_titles(tr.jobs)
    if named:
        print(f"  Filled in or tidied {len(named)} job title(s) from their emails.")
    board = email_review.load()
    learned, senders = email_review.memory(board)
    match_all(tr.jobs, mails, {**{k: v[0] for k, v in threads.items()}, **learned}, senders)
    results["board"] = board
    for m in mails:
        try:
            apply_message(tr, m, results, threads)
        except Exception as e:  # one bad email shouldn't stop the run
            print(f"  (skipped one email: {type(e).__name__})")
    board = results.pop("board")
    ai_n = sum(1 for m in mails if m["cls"].get("ai"))
    if ai_n:
        print(f"\n  Read by the AI: {ai_n}. By the rules alone: {len(mails) - ai_n}.")

    followups(tr, results)
    if PREVIEW:
        finish_preview(results)
        return
    cutoff = (today() - dt.timedelta(days=KEEP_DAYS)).isoformat()
    state["seen"] = {k: v for k, v in state["seen"].items() if v >= cutoff}
    state["threads"] = {k: v for k, v in threads.items() if v[1] >= cutoff}
    trim_answers()
    regues = email_review.refresh(board, tr.jobs)  # with the applications this run added
    email_review.merge_save(board)
    counts = tr.save()
    save_state(state)
    print("\n  " + "-" * 40)
    print(f"  Job emails found:     {results['emails']}")
    print(f"  Jobs updated:         {results['updated']}")
    print(f"  Jobs added:           {results['added']}")
    print(f"  Follow-ups suggested: {results['followups']}")
    print(f"  Marked ghosted:       {results['ghosted']}")
    ask = len(email_review.waiting(board))
    if regues:
        print(f"  New guesses for {regues} email(s) waiting on My Job Board > Emails .")
    print(f"  Needs your review:    {results['review']}" + (f"  ({ask} waiting: open My Job Board > Emails and pick the job)" if ask else ""))
    print(f"\n  To Apply: {counts['To Apply']}   Applied: {counts['Applied']}   Closed: {counts['Closed']}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n  Stopped. Nothing was saved from this run.")
