"""Which postings are for you: title keywords, skip and senior words, places, and your Watchlist's own limits."""
from __future__ import annotations

import re

import geo
from common import split_list
from scoring import senior_reason, title_hits, title_rx


def is_active(w):
    return bool(w.get("url")) and str(w.get("active") or "Yes").lower().startswith("y")


def parse_keywords(v):
    """Watchlist 'Extra title keywords': added to your main list, or with 'only:' used instead of it."""
    txt = str(v or "").strip()
    only = bool(re.match(r"only\s*:", txt, re.I))
    if only:
        txt = re.sub(r"^only\s*:", "", txt, flags=re.I)
    return split_list(txt), only


def title_ok(title, s, extra_terms, only=False):
    terms, hit = title_hits(title, s, extra_terms, only)
    if terms and not hit:
        return False, "no title keyword"
    # a skip/senior word that is part of a title term you asked for doesn't count:
    # term 'associate product manager' lets that title through despite 'manager' (but 'Senior ...' is still skipped)
    skip = [w for w in split_list(s.get("watch_exclude")) + split_list(s.get("dealbreakers"))
            if not any(title_rx(w).search(h) for h in hit)]
    bad = next((w for w in skip if title_rx(w).search(title)), None)
    if bad:
        return False, f"skip word: {bad}"
    if str(s.get("watch_skip_senior") or "Yes").lower().startswith("y"):
        sr = senior_reason(title, s, hit)
        if sr is not None:
            return False, f"senior: {sr}"
    return True, ""


def outside_us(title, loc):
    """True for a posting outside the US: a German/French gender tag in the title, or a foreign place/country
    that isn't also a US place."""
    loc = str(loc or "")
    if geo.foreign_tag(title):
        return True
    return geo.is_foreign(title, loc) and not geo.us_city(geo.locate(loc), loc)


def unclear_place(loc: str) -> bool:
    """A location the map can't place (e.g. 'Caesarea' or 'IL - Kfar Saba'): worth a closer look."""
    loc = str(loc or "").strip()
    if not loc or re.search(r"\bremote\b", loc, re.I) or geo.is_foreign("", loc):
        return False
    return not geo.locate(loc)


def matches(job, s, extra_terms, geo_cfg, only=False):
    """Return (ok, reason, area_label, area_type)."""
    ok, why = title_ok(job["title"], s, extra_terms, only)
    if not ok:
        return False, why, None, None
    loc = job["location"]
    allowed = {a.strip().lower() for a in split_list(s.get("watch_areas"))}
    if outside_us(job["title"], loc):
        return ("outside us" in allowed), "location", "Outside US", "Outside US"
    if re.search(r"\bremote\b", loc, re.I):
        return ("remote" in allowed), "location", "Remote", "Remote"
    if re.fullmatch(r"\d+ locations?", loc.strip(), re.I) or not loc.strip():
        return True, "", "? (several/unknown locations)", None  # don't miss it: check by hand
    res = geo.classify(loc, geo_cfg)
    at = res.get("area_type")
    if at is None:
        return True, "", res.get("area") or "?", None
    return (at.lower() in allowed), "location", res.get("area"), at


def _max_tier(w):
    """Watchlist 'Max Tier' (1-4) for a company, or None for no limit."""
    try:
        v = int(float(str(w.get("max_tier") or "").strip()))
        return v if 1 <= v <= 4 else None
    except ValueError:
        return None


def area_name(loc, geo_cfg):
    """Which of your areas a posting is in: an Areas-tab name, Home, Region, Elsewhere, Outside US or Remote."""
    loc = str(loc or "")
    if re.search(r"\bremote\b", loc, re.I):
        return "Remote"
    if geo.is_foreign("", loc) and not geo.us_city(geo.locate(loc), loc):
        return "Outside US"
    res = geo.classify(loc, geo_cfg)
    if not res.get("area_type"):
        return None
    name = str(res.get("area") or "").split(" · ")[0].strip()
    return name if name and name != "?" else None


def area_hit(area, name):
    """Does what you typed (e.g. 'LA', 'philly') name this area? Matches the start of a word: 'LA' fits
    'LA metro' but not 'Wallops Island'. Takes an area name, a match label or a 'Where they post' part."""
    name = re.sub(r"\s+\d+$", "", str(name or "").split(" · ")[0]).strip().lower()
    return bool(re.search(r"(?<![a-z0-9])" + re.escape(area.strip().lower()), name))


def where_summary(posts, geo_cfg, top=4):
    """'Boston metro 12 · LA metro 5 · Elsewhere 30' from the postings read in a scan."""
    counts = {}
    for pj in posts:
        for part in re.split(r";\s*", str(pj.get("location") or "")):
            a = area_name(part, geo_cfg)
            if a:
                counts[a] = counts.get(a, 0) + 1
                break
    if not counts:
        return None
    # your own areas first (biggest first), then the catch-alls
    tail = ("Region", "Elsewhere", "Remote", "Outside US")
    mine = sorted(((n, c) for n, c in counts.items() if n not in tail), key=lambda x: -x[1])
    rest = [(n, counts[n]) for n in tail if n in counts]
    shown = mine[:top] + rest
    more = len(mine) - top
    return " · ".join(f"{n} {c}" for n, c in shown) + (f" · +{more} more areas" if more > 0 else "")


def local_only(desc: str, s) -> str | None:
    """The sentence saying the job only hires people who already live nearby (Settings > Watch: local-candidates-only
    wording), or None."""
    for w in split_list(s.get("watch_local_only")):
        m = re.search(re.escape(w), desc or "", re.I)
        if m:
            a = max(desc.rfind(".", 0, m.start()), desc.rfind("\n", 0, m.start())) + 1
            b = min([x for x in (desc.find(".", m.end()), desc.find("\n", m.end())) if x != -1] or [len(desc)])
            return re.sub(r"\s+", " ", desc[a:b]).strip()
    return None
