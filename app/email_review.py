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
        "before": before or {}, "after": snap(job) if job and kind == "auto" else {},
        "answer": None, "saved": False}


def memory(d: dict, today=None) -> tuple:
    """({message id: job id}, {sender address: job id}) from your answers."""
    today = today or dt.date.today()
    cutoff = (today - dt.timedelta(days=SENDER_DAYS)).isoformat()
    return dict(d["threads"]), {a: v["job"] for a, v in d["senders"].items() if v.get("date", "") >= cutoff}


def answer(d, item_id, job) -> dict:
    """Your answer: a job id, 'none' (not about a job you track), or None to take it back."""
    it = d["items"][item_id]
    c = it.get("counted")
    if c:
        if c in ("among", "asked_only"):
            d["stats"]["asked"] -= 1
        if c in ("among", "auto_fixed"):
            d["stats"][c] -= 1
        it["counted"] = None
    for k in [it["id"], *it.get("refs", [])]:
        if d["threads"].get(k) == it.get("answer"):
            d["threads"].pop(k, None)
    s = d["senders"].get(it["from_addr"])
    if s and s.get("job") == it.get("answer"):
        d["senders"].pop(it["from_addr"], None)
    it["answer"], it["saved"] = (str(job) if job is not None else None), False
    if job is None:
        return it
    # how well it's doing: for questions, was the right job among its guesses; for its own matches, a fix = wrong
    if it["kind"] == "auto":
        it["counted"] = "auto_fixed"
    else:
        d["stats"]["asked"] += 1
        it["counted"] = "among" if str(job) in it.get("options", []) else None
        if it["counted"]:
            d["stats"]["among"] += 1
        else:
            it["counted"] = "asked_only"
    if it["counted"] in ("auto_fixed",):
        d["stats"]["auto_fixed"] += 1
    if job != "none":
        for k in [it["id"], *it.get("refs", [])]:
            d["threads"][k] = str(job)
        if personal(it["from_addr"], it.get("shared")):
            d["senders"][it["from_addr"]] = {"job": str(job), "date": dt.date.today().isoformat()}
    return it


def waiting(d) -> list:
    return [it for it in d["items"].values() if it["kind"] == "ask" and it.get("answer") is None]


def trim(d, today=None):
    cutoff = ((today or dt.date.today()) - dt.timedelta(days=KEEP_DAYS)).isoformat()
    d["items"] = {k: it for k, it in d["items"].items()
                  if (it["kind"] == "ask" and it.get("answer") is None) or not it.get("saved") or it["date"] >= cutoff}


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
    from common import add_log

    def to_date(v):
        return dt.date.fromisoformat(str(v)[:10]) if v else None
    by = {str(j.get("id")): j for j in tr.jobs}
    n = 0
    for it in d["items"].values():
        if it.get("answer") is None or it.get("saved"):
            continue
        when = to_date(it["date"])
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
            add_log(tr.wb, "Activity Log", [when, it["acct"], frm, it["subject"][:200], it["cat"], new.get("id"),
                                            new.get("company"), f"{what} (you picked this job on My Job Board)"])
        _mark_done(tr, it.get("link"))
        it["saved"] = True
        n += 1
    return n
