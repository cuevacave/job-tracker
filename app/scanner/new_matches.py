"""The New Matches list: its order, its columns, folding copies, rechecking it, and adding the jobs marked Add."""
from __future__ import annotations

import re
import time

import geo
from common import APP_DIR, OLD_TRACKS, split_list, to_date, today
from scanner import postings
from scanner.filters import _max_tier, outside_us, parse_keywords, title_ok
from scanner.postings import check_requirements, deadline_of, register_eightfold_domains
from scanner.records import _load_desc_cache, _log_unread
from scoring import role_of, track_of

_RULES = None  # the shared apply order (apply.py), set by fill_columns / add_marked


def fit_of(title, desc, s):
    """The rules-based Fit (0-10) for a posting, as To Apply computes it without the AI."""
    import scoring
    try:
        return scoring.fit({"title": title, "description": desc}, s, None)[0]
    except Exception:
        return None


def nm_order(r):
    """New Matches order: rows to decide (and ones marked Add) on top, greyed-out ones below, then rows already
    added or dismissed at the bottom. Within each group: the shared apply order (referral and top companies in
    Tier 1 first, then Tier 2...; see apply.py), or newest posting first if that isn't set up."""
    a = str(r.get("action") or "").strip().lower()
    group = 2 if a in ("added", "dismiss", "dismissed") else (0 if a == "add" or not r.get("filtered") else 1)
    if _RULES is not None:
        return (group,) + _RULES.row_key(r)
    p, f = to_date(r.get("posted")), to_date(r.get("found"))
    # newest posting first; ones without a posted date go after the dated ones, newest found first
    return (group, 0 if p else 1, -(p.toordinal() if p else 0), -(f.toordinal() if f else 0))


def merge_copies(rows):
    """Fold word-for-word copies of one job into one row: same company, title and location AND the same description
    (job numbers aside), e.g. a company opening 4 identical 'Project Engineer' requisitions. The kept row lists the
    other links in 'Same Job, Other Links'. Only undecided rows are folded away; a row you added or dismissed is kept
    and its new copies fold into it. Jobs that share a title but differ in their description stay separate."""
    import difflib
    cache = _load_desc_cache()

    def body(r):
        t = (cache.get(r.get("link")) or {}).get("t") or ""
        t = re.sub(r"\b(?:R-?\d{4,}|JR\d+|J-\d+|REQ\d+|\d{5,})\b", " ", t)
        return re.sub(r"\s+", " ", t).strip()[:6000]

    groups = {}
    for r in rows:
        if not (r.get("title") and isinstance(r.get("link"), str)):
            continue
        k = (str(r.get("company") or "").lower(), re.sub(r"\W+", " ", str(r["title"]).lower()).strip(),
             str(r.get("location") or "").lower().strip())
        groups.setdefault(k, []).append(r)
    drop = set()
    for g in groups.values():
        if len(g) < 2:
            continue
        # keep: a row you acted on, else the one found first
        g = sorted(g, key=lambda r: (0 if str(r.get("action") or "").strip() else 1, str(r.get("found") or "")))
        texts = [body(r) for r in g]
        for i, main in enumerate(g):
            if id(main) in drop or not texts[i] or len(texts[i]) < 200:
                continue
            for j in range(i + 1, len(g)):
                r = g[j]
                if id(r) in drop or str(r.get("action") or "").strip() or not texts[j]:
                    continue
                if difflib.SequenceMatcher(None, texts[i], texts[j]).ratio() < 0.98:
                    continue
                links = [x for x in str(main.get("copies") or "").split("\n") if x.strip()]
                for x in [r["link"]] + [y for y in str(r.get("copies") or "").split("\n") if y.strip()]:
                    if x not in links and x != main.get("link"):
                        links.append(x)
                main["copies"] = "\n".join(links)
                drop.add(id(r))
    if not drop:
        return rows, 0
    return [r for r in rows if id(r) not in drop], len(drop)


def fill_columns(tr, rows, force=False):
    """Track, Role Type, Location Tier, Years, Fit, Apply Group and Co. Priority for New Matches rows (empty ones, or
    all with force)."""
    global _RULES
    s = tr.s
    rules = _RULES = tr.apply_rules()
    cache = _load_desc_cache()
    for r in rows:
        t = r.get("title")
        if not t:
            continue
        if force or not r.get("track") or r.get("track") in OLD_TRACKS:
            r["track"] = track_of(t, s)
        if force or not r.get("role_type"):
            r["role_type"] = role_of(t, s)
        if force or r.get("co_priority") in (None, ""):
            r["co_priority"] = tr.company_priority(r.get("company"), r.get("link"))
        if (force or r.get("loc_tier") in (None, "")) and r.get("location"):
            r["loc_tier"] = geo.classify(str(r["location"]), tr.geo_cfg).get("tier")
        # Years: the number in Requirements ("asks 2+ yrs (BS: 4+)" -> 2, for your degree), blank when not stated
        m = re.match(r"\s*asks (\d+)\+ yrs", str(r.get("requirements") or ""))
        r["years"] = int(m.group(1)) if m else None
        # Fit (0-10, the same rules-based score To Apply uses, from the saved description) and the apply group
        desc = (cache.get(r.get("link")) or {}).get("t") if isinstance(r.get("link"), str) else None
        if (force or r.get("fit") in (None, "")) and desc:
            r["fit"] = fit_of(t, desc, s)
        if r.get("deadline") in (None, "") and desc and str(r.get("action") or "").strip().lower() not in ("added", "dismiss", "dismissed"):
            r["deadline"] = deadline_of(r.get("link"), desc, r.get("posted"), r.get("found"))  # rows found before this
        r["apply_group"] = rules.group(r.get("company"), r.get("link"))


def recheck_matches(tr):
    """Re-run the current rules (title words, experience, degree, skills, pay) on New Matches rows you haven't
    added or dismissed. Only Pay, Requirements and Filtered change; no row is added, dismissed or removed."""
    import sheets
    s = tr.s
    rows = sheets.read_new_matches(tr.wb)
    todo = [r for r in rows if str(r.get("action") or "").strip().lower() not in ("added", "dismiss", "dismissed")
            and isinstance(r.get("link"), str) and r["link"].startswith("http")]
    if not todo:
        print("  No rows to recheck (every row is added or dismissed).")
        return
    extras, maxt = {}, {}
    register_eightfold_domains(sheets.read_watchlist(tr.wb))
    for w in sheets.read_watchlist(tr.wb):
        extras[str(w.get("company") or "").strip().lower()] = parse_keywords(w.get("keywords"))
        maxt[str(w.get("company") or "").strip().lower()] = _max_tier(w)
    was = {id(r): bool(r.get("filtered")) for r in todo}
    us_out_ok = "outside us" in {a.strip().lower() for a in split_list(s.get("watch_areas"))}
    cands = []
    for r in todo:
        r["filtered"] = None
        extra, only = extras.get(str(r.get("company") or "").strip().lower(), ([], False))
        ok, why = title_ok(str(r.get("title") or ""), s, extra, only)
        if not ok:  # e.g. a skip word you added since this row was found
            r["filtered"] = f"title: {why}"
            continue
        if outside_us(str(r.get("title") or ""), str(r.get("location") or "")) and not us_out_ok:
            r["filtered"] = "location: Outside US"
            continue
        mt = maxt.get(str(r.get("company") or "").strip().lower())
        tier = geo.classify(str(r.get("location") or ""), tr.geo_cfg).get("tier") if r.get("location") else None
        if mt and tier and tier > mt:
            r["filtered"] = f"location: tier {tier}, outside this company's Max Tier {mt}"
            continue
        cands.append({"pj": {"link": r["link"], "title": str(r.get("title") or "")}, "row": r, "kind": None})
    t0 = time.time()
    print(f"  Rechecking {len(todo)} rows ({len(cands)} descriptions to read; saved ones are reused)...",
          end="", flush=True)
    if cands:
        check_requirements(cands, s)
    print(f" done ({time.time() - t0:.0f}s)")
    now_f = sum(1 for r in todo if r.get("filtered") and not was[id(r)])
    un_f = sum(1 for r in todo if not r.get("filtered") and was[id(r)])
    unread = sum(1 for r in todo if str(r.get("requirements") or "").startswith("not checked"))
    fill_columns(tr, rows, force=True)
    n_pay = _refresh_missing_pay(tr)
    rows, n_copies = merge_copies(rows)
    rows.sort(key=nm_order)  # real first
    sheets.write_new_matches(tr.wb, rows, n_new=0)
    tr.save()
    print(f"  {now_f} newly greyed, {un_f} no longer greyed, {unread} couldn't be read (kept, marked 'not checked').")
    if n_copies:
        print(f"  {n_copies} identical cop{'ies' if n_copies != 1 else 'y'} folded into one row (see 'Same Job, Other Links').")
    _log_unread([r for r in todo if str(r.get("requirements") or "").startswith("not checked") and not r.get("filtered")])
    for r in todo:
        if r.get("filtered") and not was[id(r)]:
            print(f"    greyed: {str(r.get('company'))[:18]:18} {str(r.get('title'))[:44]:44} {str(r['filtered'])[:70]}")
    for r in todo:
        if not r.get("filtered") and was[id(r)]:
            print(f"    kept now: {str(r.get('company'))[:18]:18} {str(r.get('title'))[:44]}")


def add_marked(tr, ai=None):
    """Add the New Matches rows you marked 'Add' in Excel (or chose at the prompt): no questions, no AI, saved
    every 5 jobs so nothing is lost if the Mac sleeps. Jobs without pay are listed at the end (and in
    app/debug/no_pay.txt) so the pay reader can be checked."""
    import add_job
    import sheets
    from common import fmt_pay

    class _NoAI:  # the AI makes adding slow; Rescore Jobs can use it later
        enabled, reason, model = False, "skipped for speed", ""

        def __getattr__(self, name):
            return lambda *a, **k: None

    global _RULES
    register_eightfold_domains(sheets.read_watchlist(tr.wb))
    _RULES = tr.apply_rules()
    rows = sheets.read_new_matches(tr.wb)
    todo = [r for r in rows if str(r.get("action") or "").strip().lower() == "add" and r.get("link")]
    if not todo:
        return 0
    print(f"\n  Adding {len(todo)} job(s)...")
    t0 = time.time()
    added, unread, no_pay = [], [], []

    def checkpoint():
        sheets.write_new_matches(tr.wb, sorted(rows, key=nm_order), n_new=0)
        tr.save()

    for i, r in enumerate(todo, 1):
        try:
            res = add_job.add_one(tr, _NoAI(), r["link"], quick=True,
                                  hint={"title": r.get("title"), "location": r.get("location"),
                                        "company": r.get("company"), "source": r.get("source"),
                                        "posted": to_date(r.get("posted")), "pay": r.get("pay"),
                                        "deadline": r.get("deadline")})
        except Exception as e:
            res = "unread"
            print(f"  ! {str(r.get('company'))[:18]} - {str(r.get('title'))[:45]}: {type(e).__name__}")
        if res in ("added", "exists"):
            r["action"] = "Added"
            j = tr.find_by_link(r["link"])
            if res == "added" and j is not None:
                added.append(j)
                if r.get("copies"):
                    more = " ".join(x for x in str(r["copies"]).split("\n") if x.strip())
                    j["notes"] = (str(j.get("notes") or "") + f" [Same job also posted at: {more}]").strip()
                if not j.get("pay_min"):
                    no_pay.append(j)
            elif res == "exists":
                print(f"  = already on your list: {str(r.get('company'))[:18]} - {str(r.get('title'))[:45]}")
        else:
            unread.append(r)
            print(f"  ? couldn't read (left marked Add; may be closed): {str(r.get('company'))[:18]} - "
                  f"{str(r.get('title'))[:45]}")
        if i % 5 == 0:
            checkpoint()
    checkpoint()
    print(f"\n  Added {len(added)} job(s) in {time.time() - t0:.0f}s to the To Apply tab." +
          (f" {len(unread)} couldn't be read." if unread else ""))
    if no_pay:
        print(f"  {len(no_pay)} without pay in the posting (left blank):")
        for j in no_pay:
            print(f"    #{j['id']} {str(j.get('company'))[:18]} - {str(j.get('title'))[:45]}  ({j.get('location') or '?'})")
        try:
            (APP_DIR / "debug").mkdir(exist_ok=True)
            with open(APP_DIR / "debug" / "no_pay.txt", "a", encoding="utf-8") as f:
                for j in no_pay:
                    f.write(f"{today()} | #{j['id']} | {j.get('company')} | {j.get('title')} | {j.get('location')} | "
                            f"{j.get('link')}\n")
        except OSError:
            pass
    return len(added)


def _refresh_missing_pay(tr):
    """Saved jobs (To Apply) with no pay: read the posting again and fill pay if it's there now (the readers
    improve, and some sites keep pay outside the description)."""
    from common import parse_pay
    todo = [j for j in tr.jobs if j.get("status") == "Saved" and not j.get("pay_min")
            and str(j.get("link") or "").startswith("http")]
    if not todo:
        return 0
    descs = postings.fetch_descriptions([{"pj": {"link": j["link"], "title": str(j.get("title") or "")}} for j in todo])
    n = 0
    for j in todo:
        text = descs.get(j["link"])
        if not text:
            continue
        lo, hi, unit = parse_pay(text)
        if lo:
            j["pay_min"], j["pay_max"], j["pay_unit"] = lo, hi, unit
            if len(text) > len(str(j.get("description") or "")):
                j["description"] = text
            n += 1
    if n:
        print(f"  Filled in pay for {n} saved job(s) on To Apply.")
    return n
