"""Which tracked job is an email about? Used by Check Email.

In order: the requisition ID, the same conversation as an email already matched, then company plus job title (the
subject before the body, the most exact title first). An email can't be about a job applied to later. When several
jobs still fit, it says so instead of guessing."""
from __future__ import annotations

import datetime as dt
import re
from urllib.parse import unquote, urlparse

from common import CLOSED, job_ref, to_date

STOP = {"inc", "llc", "ltd", "corp", "corporation", "co", "company", "the", "group", "holdings", "plc", "lp",
        "technologies", "technology", "solutions", "services", "international", "usa", "us", "na", "careers",
        "jobs", "talent", "team", "recruiting", "hiring", "hr", "noreply", "no", "reply", "do", "not"}
# First words shared by unrelated employers, or that are people's names: these never identify a company alone.
COMMON_FIRST = {"applied", "general", "boston", "advanced", "american", "national", "united", "first", "global",
                "precision", "smith", "blue", "johns", "johnson", "black", "edwards", "standard", "sierra", "carnegie",
                "della", "titan", "naval", "leonardo", "morgan", "new", "north", "south", "west", "east", "pacific",
                "atlantic", "carl", "thornton", "electromechanical", "machina", "universal", "digital", "energy"}
ROLE = re.compile(r"\b(engineer(ing)?|technician|designer|manager|analyst|scientist|specialist|coordinator|developer|"
                  r"representative|planner|architect|inspector|machinist|supervisor|associate|intern|consultant)\b", re.I)
LEVELS = {"1", "2", "3", "4", "5"}
SENIOR = {"senior", "staff", "principal", "lead", "chief"}
WORDS = {"i": "1", "ii": "2", "iii": "3", "iv": "4", "sr": "senior", "asc": "associate", "assoc": "associate",
         "engr": "engineer", "mfg": "manufacturing", "dev": "development", "mech": "mechanical"}


def norm(s) -> str:
    s = re.sub(r"[^a-z0-9 ]+", " ", str(s or "").lower())
    return " ".join(w for w in s.split() if w not in STOP)


def toks(s) -> list:
    return [WORDS.get(w, w) for w in re.findall(r"[a-z0-9]+", str(s or "").lower())]


def has(phrase: str, text: str) -> bool:
    return bool(phrase) and f" {phrase} " in f" {text} "


def core_name(company) -> str:
    """The company without notes: 'Voyager Technologies (Astrobotic)' -> 'voyager', 'X incl Y' -> 'x'."""
    s = re.sub(r"\(.*?\)", " ", str(company or ""))
    return norm(re.split(r"\s+incl(?:uding|\.)?\s+", s, flags=re.I)[0]) or norm(company)


def company_score(company, m, guess="") -> float:
    """How strongly this email points at this company (3 or more = it's from or about them)."""
    comp = core_name(company)
    if not comp:
        return 0
    words = comp.split()
    first = words[0]
    alone = first not in COMMON_FIRST and len(first) > 2 and (len(words) == 1 or len(first) > 3)
    two = " ".join(words[:2]) if len(words) > 2 else ""  # 'johns hopkins' for Johns Hopkins APL
    addr = str(m.get("from_addr") or "").lower()
    local, _, domain = addr.partition("@")
    subject, name, body = norm(m.get("subject")), norm(m.get("from_name")), norm(str(m.get("body") or "")[:3000])
    dom = norm(re.sub(r"[.\-_]", " ", domain))
    shared = m.get("shared_sender")  # Workday and the like: the employer is in the part before the @
    sender = f"{dom} {norm(re.sub(r'[.+_-]', ' ', local))}" if shared else dom
    g = norm(guess)
    robot = shared or re.search(r"no.?reply|career|talent|recruit|notif|\bhr\b|jobs", addr)
    sc = 0.0
    if g and (g == comp or has(comp, g) or (two and has(two, g)) or (alone and has(first, g))):
        sc += 4
    if has(comp, subject) or (two and has(two, subject)):
        sc += 3
    compact = comp.replace(" ", "")
    if has(comp, name) or (two and has(two, name)) or has(comp, sender) or (alone and has(first, sender)) \
            or (alone and robot and has(first, name)) \
            or (len(compact) > 3 and compact in (domain + (" " + local if shared else "")).replace("-", "")) \
            or first.upper() in re.findall(r"\(([A-Z]{2,6})\)", str(m.get("from_name") or "")):  # 'Some Long Name (SLN)'
        sc += 3
    if has(comp, body):
        sc += 1
    return sc


# ------------------------------------------------------------------ titles
def title_variants(title) -> list:
    """[(words, how exact)]: the whole title, without its (notes), and its first part ('X - Early Career' -> X)."""
    full = str(title or "")
    out, seen = [], set()
    plain = re.sub(r"\(.*?\)|\[.*?\]", " ", full)
    head = re.split(r"\s+[-–—|/]\s+|\s[-–—]|[:,;|]", plain)[0]
    for text, extra in ((full, 0.5), (plain, 0.3), (head, 0.0)):
        t = tuple(toks(text))
        if len(t) >= 2 and t not in seen and (extra or ROLE.search(text)):
            seen.add(t)
            out.append((t, len(t) + extra))
    return out


def find_title(title, words: list) -> float:
    """How exactly this title appears in the text (0 = it doesn't). 'Engineer' isn't found in 'Engineer II', nor in
    'Senior Engineer'."""
    best = 0.0
    for t, strength in title_variants(title):
        n = len(t)
        if strength <= best:
            continue
        for i in range(len(words) - n + 1):
            if tuple(words[i:i + n]) != t:
                continue
            after = words[i + n] if i + n < len(words) else ""
            before = words[i - 1] if i else ""
            if (after in LEVELS and t[-1] not in LEVELS) or (before in SENIOR and t[0] not in SENIOR):
                continue
            best = strength
            break
    return best


def initials_match(title, words: list) -> bool:
    """'DE II' in a subject for 'Development Engineer II'."""
    t = next((v for v, _ in title_variants(re.sub(r"\(.*?\)", " ", str(title or "")))), ())
    if len(t) < 3 or t[-1] not in LEVELS:
        return False
    short = ["".join(w[0] for w in t[:-1]), t[-1]]
    return any(words[i:i + 2] == short for i in range(len(words) - 1))


_T = r"(?P<t>[A-Z0-9][^|\n]{4,110}?)"
SUBJECT_TITLE = [re.compile(p, re.I) for p in (
    rf"\b(?:position|role|job) (?:of|as)(?: an?| the)? {_T}(?: at | with |[.!|]|$)",
    rf"\b(?:applying|applied|application|interview(?: with you)?|selected|status|considered) (?:to|for)(?: the)?(?: position of)?[\s\u200b]+{_T}(?: at | with |[.!|]|$)",
    rf"\b(?:update on|update:|application:)(?: your application:?)? *{_T}(?: at | with |[.!|]|$)",
    rf"^{_T} at [^:]+: thank",
    rf"^{_T} position at ",
    rf"\| *(?:R[-\d]+ )?{_T}$")]
BODY_TITLE = [re.compile(p) for p in (
    r"\b[Ff]or (?:the |our |an? )?(?:position of |role of |open )?(?P<t>[A-Z0-9][\w&/,.()\-–: ]{4,90}?) (?:position|role|opening|opportunity|vacancy)\b",
    r"\b(?:pursuing|interest in) (?:the|our) (?P<t>[A-Z0-9][\w&/,.()\-–: ]{4,90}?) (?:position|role|opening|opportunity|vacancy)\b",
    r"\bfor (?:the )?job: (?P<t>[A-Z][\w&/,()\-– ]{4,90}?)(?: If |[.!\n]|$)",
    r"\b(?:position|role) (?:of|as)(?: an?| the)? (?P<t>[A-Z][\w&/()\-– ]{4,90}?)(?: at | with |[.,!\n]|$)")]


def stated_title(patterns, text) -> str:
    for rx in patterns:
        for mm in rx.finditer(text or ""):
            t = re.sub(r"\s+", " ", mm.group("t")).strip(" -–:,")
            t = re.sub(r"^(?:[A-Z]{1,4}-?\d{4,}|\d{4,}(?:-\d+)?)[ :–-]+", "", t)  # '2026-74866 Mechanical Engineer'
            if ROLE.search(t) and not re.match(r"(your|you|update|thank|the status|application)\b", t, re.I):
                return t
    return ""


def title_in(subject, body="", company="") -> str:
    """The job title an email names ('' if none): its subject before its text."""
    subject = re.sub(r"[\s\u200b]+", " ", str(subject or "")).strip()
    t = stated_title(SUBJECT_TITLE, subject) or stated_title(BODY_TITLE, str(body or "")[:4000])
    if not t and company and subject.lower().endswith(f" - {company.lower()}"):  # 'Mechanical Engineer - Acme'
        head = subject[:-len(company) - 3].strip()
        t = head if ROLE.search(head) and len(head) < 90 else ""
    return clean_title(t)[0]


def clean_title(t) -> tuple:
    """(title, requisition number stuck to its end): 'Development Engineer-590087' -> that title and number."""
    t = re.sub(r"\s+(?:job|position|application)?\s*(?:was|has been|is) (?:submitted|received).*$", "", str(t or ""), flags=re.I)
    m = re.search(r"\s*[-–#]\s*(\d{5,})$", t)
    return (t[:m.start()].strip(), m.group(1)) if m else (t.strip(), "")


def similar(a, b) -> float:
    """0-1: how much two titles share. Different levels (I and II) are different jobs."""
    x, y = set(toks(re.sub(r"\(.*?\)", " ", str(a or "")))), set(toks(re.sub(r"\(.*?\)", " ", str(b or ""))))
    if not x or not y or (x & LEVELS and y & LEVELS and not (x & y & LEVELS)):
        return 0.0
    return len(x & y) / len(x | y)


# ------------------------------------------------------------------ requisition IDs
def job_ids(job) -> set:
    """The digits of the job's requisition ID, and long numbers in its link."""
    out = set()
    ref = job_ref(job.get("link"), job.get("description"))
    if ref:
        out.add(re.sub(r"\D", "", ref))
    out |= set(re.findall(r"\d{5,}", unquote(urlparse(str(job.get("link") or "")).path)))
    return {i.lstrip("0") for i in out if len(i.lstrip("0")) >= 5}


def email_ids(m) -> set:
    text = f"{m.get('subject')}\n{str(m.get('body') or '')[:6000]}"
    text = re.sub(r"https?://\S+", " ", text)
    return {i.lstrip("0") for i in re.findall(r"\d{5,}", text)}


REF_IN_EMAIL = re.compile(r"\b[A-Z]{1,4}-?\d{5,}\b|\b20\d\d-\d{4,6}\b|(?:requisition|req\.?|job)\s*(?:id|#|number|no\.?)\s*[:#]?\s*[A-Z]{0,4}-?(\d{4,})",
                          re.I)


def stated_refs(m) -> set:
    """Requisition IDs the email states (J-00352532, R12345, "Job ID: 12345"), as digits."""
    text = re.sub(r"https?://\S+", " ", f"{m.get('subject')}\n{str(m.get('body') or '')[:6000]}")
    out = set()
    for x in REF_IN_EMAIL.finditer(text):
        d = re.sub(r"\D", "", x.group(0)).lstrip("0")
        if len(d) >= 4:
            out.add(d)
    return out


def ref_in(m) -> str:
    """The requisition ID an email states, as written ('J-00352532', '8763'), if it states exactly one."""
    if len(stated_refs(m)) != 1:
        return ""
    text = re.sub(r"https?://\S+", " ", f"{m.get('subject')}\n{str(m.get('body') or '')[:6000]}")
    ref = next(x.group(0) for x in REF_IN_EMAIL.finditer(text) if len(re.sub(r"\D", "", x.group(0)).lstrip("0")) >= 4)
    return re.sub(r"(?i)^(?:requisition|req\.?|job)\s*(?:id|#|number|no\.?)\s*[:#]?\s*", "", ref)


def ruled_out(j, refs, when) -> bool:
    """Can't be the job the email is about: the email names a requisition ID and this job's is another one, or the
    job was posted after the email arrived (3 days of slack: posting dates are often approximate)."""
    if refs:
        ref = job_ref(j.get("link"), j.get("description"))
        d = re.sub(r"\D", "", ref or "").lstrip("0")
        if d and d not in refs:
            return True
    p = to_date(j.get("posted"))
    p = p.date() if isinstance(p, dt.datetime) else p
    w = when.date() if isinstance(when, dt.datetime) else when
    return isinstance(p, dt.date) and isinstance(w, dt.date) and p > w + dt.timedelta(days=3)


# ------------------------------------------------------------------ the match
class Match:
    """kind: 'job' (found), 'unapplied' (found, but it isn't marked Applied), 'several' (options), 'other' (the
    company is tracked, but not this job), 'none' (no tracked company)."""

    def __init__(self, kind, job=None, why="", options=(), stated=""):
        self.kind, self.job, self.why, self.options, self.stated = kind, job, why, list(options), stated

    def __repr__(self):
        return f"<{self.kind} {(self.job or {}).get('title')} {self.why}>"


def applied_on(j):
    d = to_date(j.get("date_applied"))
    return d if isinstance(d, dt.date) else None


def is_applied(j) -> bool:
    return j.get("applied") == "Yes"


def later(j, when) -> bool:
    """Applied to after this email arrived (a day of slack for time zones and late record-keeping)."""
    d = applied_on(j)
    return bool(d and when and d > when + dt.timedelta(days=1))


def _narrow(jobs, m, when, cat, by_title):
    """Tell apart jobs that fit equally well: applied ones first, then place, then dates."""
    jobs = [j for j in jobs if is_applied(j)] or jobs
    if len(jobs) > 1:
        text = f"{m.get('subject')} {str(m.get('body') or '')[:3000]}".lower()
        here = [j for j in jobs if (c := str(j.get("location") or "").split(",")[0].split(">")[-1].split(":")[0].strip().lower())
                and len(c) > 3 and c not in ("united states", "remote") and c in text]
        if len(here) == 1:
            return here, "its location"
    if len(jobs) > 1 and cat == "Applied" and when:
        near = [j for j in jobs if applied_on(j) and abs((applied_on(j) - when).days) <= 1]
        if len(near) == 1:
            return near, "the application date"
    if len(jobs) > 1 and by_title and cat != "Applied":  # the same title twice: the one still waiting for an answer
        waiting = [j for j in jobs if j.get("status") not in CLOSED]
        if len(waiting) == 1:
            return waiting, "the only one still open"
    return jobs, ""


def _found(job, why):
    return Match("job" if is_applied(job) else "unapplied", job, why)


def match(jobs, m, guess="", when=None, cat=None, title="") -> Match:
    """m: subject, body, from_name, from_addr, shared_sender. guess / title: the company and job title already read
    from the email, if any."""
    refs = stated_refs(m)
    jobs = [j for j in jobs if not ruled_out(j, refs, when)]
    scored = [(company_score(j.get("company"), m, guess), j) for j in jobs]
    ids = email_ids(m)
    if ids:
        hits = [j for sc, j in scored if sc >= 1 and ids & job_ids(j)]
        if hits:
            hits, _ = _narrow(hits, m, when, cat, True)
            if len(hits) == 1:
                return _found(hits[0], "requisition ID")
    top = max((sc for sc, _ in scored), default=0)
    if top < 3:  # the employer is only named in the text (tt@myworkday.com): enough with the job's title or date
        named = [j for sc, j in scored if sc >= 1 and not later(j, when) and is_applied(j)]
        words = toks(f"{m.get('subject')} {str(m.get('body') or '')[:4000]}")
        hits = [j for j in named if find_title(j.get("title"), words)]
        if m.get("shared_sender") and not hits and len(named) == 1:
            return _found(named[0], "your only application there by then")
        return _found(hits[0], "job title in the email") if len(hits) == 1 else Match("none")
    best = {(core_name(j.get("company")).split() or [""])[0] for sc, j in scored if sc == top}
    family = [j for sc, j in scored if sc >= 3 and (core_name(j.get("company")).split() or [""])[0] in best]
    pool = [j for j in family if not later(j, when)]
    subject, body = toks(m.get("subject")), toks(str(m.get("body") or "")[:4000])

    for words, where in ((subject, "job title in the subject"), (body, "job title in the email")):
        hits = [(find_title(j.get("title"), words), j) for j in pool]
        if where.endswith("subject"):
            hits = [(s or (1.0 if initials_match(j.get("title"), words) else 0), j) for s, j in hits]
        most = max((s for s, _ in hits), default=0)
        if most:
            found, how = _narrow([j for s, j in hits if s == most], m, when, cat, True)
            if len(found) == 1:
                return _found(found[0], where + (f", then {how}" if how else ""))
            return Match("several", why="the same job title", options=found)
        said = stated_title(SUBJECT_TITLE, re.sub(r"\s+", " ", str(m.get("subject") or ""))) if where.endswith("subject") \
            else (title or stated_title(BODY_TITLE, str(m.get("body") or "")[:4000]))
        if said:
            near = [(similar(said, j.get("title")), j) for j in pool]
            most = max((s for s, _ in near), default=0)
            if most >= 0.6:
                found, how = _narrow([j for s, j in near if s == most], m, when, cat, True)
                if len(found) == 1:
                    return _found(found[0], "a very similar job title" + (f", then {how}" if how else ""))
                return Match("several", why="similar job titles", options=found, stated=said)
            return Match("other", stated=said, options=[j for j in family if similar(said, j.get("title")) >= 0.6])

    mine = [j for j in pool if is_applied(j)]
    if len(mine) == 1:
        return _found(mine[0], "your only application there by then")
    if not mine:
        return Match("other", options=[])
    found, how = _narrow(mine, m, when, cat, False)
    if len(found) == 1:
        return _found(found[0], how)
    return Match("several", why="the email doesn't say which job", options=found)
