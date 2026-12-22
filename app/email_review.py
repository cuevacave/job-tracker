"""The emails Check Email wasn't sure about, and the ones it matched by itself, for My Job Board's Emails tab.

Your answers are remembered (app/email_review.json, private): later emails in the same conversation, or from the
same recruiter's own address, go to that job without asking. An answer changes the tracker when the board saves to
the workbook, like your other decisions. Kept: a few lines of each email, never the whole text."""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

PATH = Path(__file__).resolve().parent / "email_review.json"
FIELDS = ("status", "applied", "date_applied", "next_action", "last_update", "contact", "email_log")
KEEP_DAYS = 60     # matched emails, and answered ones, are shown this long
SENDER_DAYS = 120  # a recruiter's emails go to the job you picked for this long
ROBOT = re.compile(r"no.?reply|do.?not.?reply|notif|career|talent|recruit|jobs?@|hr@|hiring|people|system|workday|"
                   r"calendly|greenhouse|lever|icims|successfactors|ns2cloud|myworkday|applytojob|bamboohr", re.I)


def load() -> dict:
    try:
        d = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    for k in ("items", "senders", "threads"):
        d.setdefault(k, {})
    for a in [a for a in d["senders"] if "|" not in a]:  # remembered by address alone (first version)
        v = d["senders"].pop(a)
        it = next((i for i in d["items"].values() if i["from_addr"] == a and i.get("answer") == v["job"]), None)
        if it:
            d["senders"][sender_key(a, it.get("from_name"))] = v
    d.setdefault("stats", {})
    for k in ("asked", "among", "auto_fixed"):
        d["stats"].setdefault(k, 0)
    return d


def save(d: dict):
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, default=str), encoding="utf-8")
    tmp.replace(PATH)


def _plain(v):
    return v.isoformat()[:10] if isinstance(v, (dt.date, dt.datetime)) else v


def snap(job) -> dict:
    return {k: _plain(job.get(k)) for k in FIELDS}


def personal(addr, shared=False) -> bool:
    """A person's own address (a recruiter), not a system that writes for many jobs."""
    return bool(addr) and not shared and not ROBOT.search(addr)


def hints(m, jobs) -> dict:
    """{job id: what in the whole email points to it}: its city or requisition ID, when only some of the jobs have it."""
    from common import job_ref
    text = f"{m.get('subject') or ''} {m.get('body') or ''}".lower()
    out = {}
    for j in jobs:
        city = str(j.get("location") or "").split(",")[0].split("(")[0].strip()
        try:
            ref = job_ref(str(j.get("link") or ""), "") or ""
        except Exception:
            ref = ""
        if ref and len(ref) >= 4 and ref.lower() in text:
            out[str(j.get("id"))] = f"requisition {ref}"
        elif len(city) >= 4 and re.search(r"\b" + re.escape(city.lower()) + r"\b", text):
            out[str(j.get("id"))] = city
    return out if len(out) < len(list(jobs)) else {}


def snippet(body) -> str:
    return " ".join(str(body or "").split())[:600]


def add(d, m, cat, kind, job=None, options=(), why="", what="", before=None, company=""):
    """Note an email for the board: kind 'ask' (which job?) or 'auto' (matched by itself)."""
    old = d["items"].get(m["msgid"])
    if old and old.get("answer") is not None:
        return
    d["items"][m["msgid"]] = {
        "id": m["msgid"], "kind": kind, "date": _plain(m["date"]), "acct": m.get("acct"),
        "from_name": m.get("from_name") or "", "from_addr": m.get("from_addr") or "",
        "shared": bool(m.get("shared_sender")), "subject": m.get("subject") or "", "cat": cat,
        "snippet": snippet(m.get("body")), "link": m.get("link") or "", "refs": list(m.get("refs") or [])[:20],
        "company": company or (job or {}).get("company") or "", "job": str(job["id"]) if job else None,
        "options": [str(j.get("id")) for j in options if j.get("id") is not None][:12], "why": why, "what": what,
        "hints": hints(m, options),
        "before": before or {}, "after": snap(job) if job and kind == "auto" else {},
        "answer": None, "saved": False}


def memory(d: dict, today=None) -> tuple:
    """({message id: job id}, {sender address: job id}) from your answers."""
    today = today or dt.date.today()
    cutoff = (today - dt.timedelta(days=SENDER_DAYS)).isoformat()
    return dict(d["threads"]), {a: v["job"] for a, v in d["senders"].items() if v.get("date", "") >= cutoff}
    # sender keys are sender_key(address, name)


def sender_key(addr, name="") -> str:
    """A recruiter: the address with the name shown, since a company's scheduling mailbox can write for several
    recruiters ("Philips - Kayla Chelko" <philips123@...>)."""
    return f"{str(addr or '').lower()}|{' '.join(str(name or '').lower().split())}"


def _uncount(d, it):
    c = it.get("counted")
    if c in ("among", "asked_only"):
        d["stats"]["asked"] -= 1
    if c in ("among", "auto_fixed"):
        d["stats"][c] -= 1
    it["counted"] = None


def _forget(d, it):
    for k in [it["id"], *it.get("refs", [])]:
        if d["threads"].get(k) == it.get("answer"):
            d["threads"].pop(k, None)
    key = sender_key(it["from_addr"], it.get("from_name"))
    s = d["senders"].get(key)
    if s and s.get("job") == it.get("answer"):
        d["senders"].pop(key, None)


def answer(d, item_id, job, new=None) -> list:
    """Your answer: a job id, 'none' (not about a job you track), 'new' (an application to add; new = its company,
    title, ref and date applied), or None to take it back. Other emails still waiting
    in the same conversation (or, for a job, from the same recruiter) get the same answer; taking it back takes
    theirs back too. Returns the emails answered."""
    it = d["items"][item_id]
    for o in d["items"].values():  # take back what an earlier answer to this email filled in
        if o.get("by") == item_id and not o.get("saved"):
            _forget(d, o)
            o.update(answer=None, by=None)
    _uncount(d, it)
    _forget(d, it)
    it["answer"], it["saved"], it["by"] = (str(job) if job is not None else None), False, None
    it["new"] = new if job == "new" else None
    if job is None:
        return [it]
    # how well it's doing: for questions, was the right job among its guesses; for its own matches, a fix = wrong
    if it["kind"] == "auto":
        it["counted"] = "auto_fixed"
        d["stats"]["auto_fixed"] += 1
    else:
        d["stats"]["asked"] += 1
        it["counted"] = "among" if str(job) in it.get("options", []) else "asked_only"
        if it["counted"] == "among":
            d["stats"]["among"] += 1
    ids = {it["id"], *it.get("refs", [])}
    me = sender_key(it["from_addr"], it.get("from_name"))
    mine = personal(it["from_addr"], it.get("shared"))
    if job not in ("none", "new"):
        for k in ids:
            d["threads"][k] = str(job)
        if mine:
            d["senders"][me] = {"job": str(job), "date": dt.date.today().isoformat()}
    done = [it]
    if it["kind"] != "ask" or job == "new":  # an added application becomes a guess for the others once it's saved
        return done
    for o in d["items"].values():
        if o is it or o["kind"] != "ask" or o.get("answer") is not None or o.get("saved"):
            continue
        same_convo = bool(ids & {o["id"], *o.get("refs", [])})
        same_person = job != "none" and mine and sender_key(o["from_addr"], o.get("from_name")) == me
        if same_convo or same_person:
            o.update(answer=str(job), by=it["id"], saved=False,
                     by_why="same conversation" if same_convo else "same recruiter")
            done.append(o)
    return done


def waiting(d) -> list:
    return [it for it in d["items"].values() if it["kind"] == "ask" and it.get("answer") is None]


def trim(d, today=None):
    cutoff = ((today or dt.date.today()) - dt.timedelta(days=KEEP_DAYS)).isoformat()
    d["items"] = {k: it for k, it in d["items"].items()
                  if (it["kind"] == "ask" and it.get("answer") is None) or not it.get("saved") or it["date"] >= cutoff}


def as_mail(it) -> dict:
    return {"subject": it["subject"], "body": it["snippet"], "from_name": it["from_name"],
            "from_addr": it["from_addr"], "shared_sender": it.get("shared")}


def refresh(d, jobs) -> int:
    """Match the emails still waiting again, against the tracker as it is now: applications added or named since
    become guesses, and jobs that can't be the one are dropped. Never answers for you. Returns how many changed."""
    import email_match
    by = {str(j.get("id")): j for j in jobs}
    n = 0
    for it in waiting(d):
        m, old = as_mail(it), it.get("options", [])
        when = dt.date.fromisoformat(str(it["date"])[:10])
        x = email_match.match(jobs, m, it.get("company") or "", when, it["cat"])
        ids = [str(j.get("id")) for j in ([x.job] if x.job is not None else x.options)]
        refs = email_match.stated_refs(m)
        still = [o for o in old if o in by and not email_match.ruled_out(by[o], refs, when)
                 and not email_match.later(by[o], when)]
        if not ids or x.why.startswith("the email doesn't say"):
            # only the excerpt is kept, so what the whole email said the first time still counts
            ids = still + [i for i in ids if i not in still]
        ids = ids[:12]
        if ids == old and " None" not in str(it.get("why")):
            continue
        found = [by[i] for i in ids]
        it["options"] = ids
        it["hints"] = {k: v for k, v in {**(it.get("hints") or {}), **hints(m, found)}.items() if k in ids}
        if x.kind == "unapplied":
            it["why"] = f"Looks like #{ids[0]} {found[0].get('title')}, but that isn't marked Applied. Did you apply to it?"
        elif len(ids) == 1:
            it["why"] = f"Looks like #{ids[0]} {found[0].get('title') or ''}".rstrip() + (f" ({x.why})." if x.why else ".")
        elif ids:
            it["why"] = "Several of your applications fit" + (f": {x.why}." if x.why else ".")
        else:
            it["why"] = "None of the applications on your tracker fit. If you did apply, add it below."
        n += 1
    return n


def merge_save(d):
    """Save Check Email's additions without losing answers you gave on the board while it ran."""
    fresh = load()
    for k, it in d["items"].items():
        if k not in fresh["items"] or fresh["items"][k].get("answer") is None:
            fresh["items"][k] = it
    trim(fresh)
    save(fresh)


def _mark_done(tr, link):
    if not link or "Needs Review" not in tr.wb.sheetnames:
        return
    for row in tr.wb["Needs Review"].iter_rows(min_row=2):
        c = row[7] if len(row) > 7 else None
        if c is not None and c.hyperlink is not None and c.hyperlink.target == link:
            row[8].value = "Yes"


def apply(tr, d) -> int:
    """Put your saved-but-not-yet-written answers into the tracker. Returns how many."""
    import check_email
    import email_match
    from common import add_log, job_ref

    def to_date(v):
        return dt.date.fromisoformat(str(v)[:10]) if v else None
    by = {str(j.get("id")): j for j in tr.jobs}
    n, fresh = 0, []

    def add_new(it, when, ref):
        """The application you asked to add, once: two emails about the same one share it."""
        w = it.get("new") or {}
        title, ref = str(w.get("title") or "").strip(), str(w.get("ref") or ref or "").strip()
        key = (email_match.core_name(w.get("company")), " ".join(email_match.toks(title)))
        for k, r, j in fresh:
            if k == key and (not r or not ref or r == ref):
                return j
        day = to_date(w.get("applied"))
        j = tr.add({"company": str(w.get("company") or "").strip(), "title": title, "applied": "Yes", "status": "Applied",
                    "date_applied": day, "last_update": when, "source": "Email",
                    "description": f"Job ID: {ref}" if ref else None,
                    "notes": "Added from an email on My Job Board." + ("" if day else f" Applied before {when:%b} {when.day}, {when.year} (date not known).")})
        fresh.append((key, ref, j))
        by[str(j["id"])] = j
        return j
    for it in d["items"].values():
        if it.get("answer") is None or it.get("saved"):
            continue
        when = to_date(it["date"])
        ref = email_match.ref_in(as_mail(it))
        added = it["answer"] == "new"
        if added:
            j = add_new(it, when, ref)
            day = j.get("date_applied")
            it["answer"] = str(j["id"])
            for k in [it["id"], *it.get("refs", [])]:
                d["threads"][k] = it["answer"]
        m = {"subject": it["subject"], "body": it["snippet"], "from_name": it["from_name"],
             "from_addr": it["from_addr"]}
        frm = f"{it['from_name']} <{it['from_addr']}>"
        moved = it["kind"] == "auto" and it.get("job") and it["answer"] != it["job"]
        if moved:  # undo what it did to the wrong job, unless something else changed that job since
            old = by.get(it["job"])
            if old is not None and str(old.get("status")) == str(it["after"].get("status")) \
                    and str(old.get("email_log") or "") == str(it["after"].get("email_log") or ""):
                for k, v in it["before"].items():
                    old[k] = to_date(v) if k in ("date_applied", "last_update") else v
                add_log(tr.wb, "Activity Log", [when, it["acct"], frm, it["subject"][:200], it["cat"], old.get("id"),
                                                old.get("company"), "Undone: you said this email is about another job"])
        new = by.get(it["answer"])
        if new is not None and (it["kind"] == "ask" or moved):
            what = check_email.apply_update(new, it["cat"], {"when": "", "needs_reply": False}, m, when)
            if added and it["cat"] != "Applied":
                new["date_applied"] = day  # the email's own date isn't when you applied
            if ref and not job_ref(new.get("link"), new.get("description")):  # later emails that name it match by it
                new["description"] = "\n".join(x for x in (str(new.get("description") or ""), f"Job ID: {ref}") if x)
            add_log(tr.wb, "Activity Log", [when, it["acct"], frm, it["subject"][:200], it["cat"], new.get("id"),
                                            new.get("company"), f"{what} ({'you added this job' if added else 'you picked this job'} on My Job Board)"])
        _mark_done(tr, it.get("link"))
        it["saved"] = True
        n += 1
    return n
