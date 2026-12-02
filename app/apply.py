"""The shared "apply first" order, used by My Job Board, New Matches, To Apply and jobs.csv.

Groups come from two Settings rows (your data, kept in the workbook): "Apply: referral companies" and
"Apply: top companies". Every other company is Other.

Order:
  1. jobs in Tier 1-2 (Home and your Areas): Referral, then Top, then Other
  2. everything else (Tier 3-4, remote, place unclear): Referral, then Top, then Other
Within a group: jobs whose fit is below "Apply: fit threshold" go last (never hidden); the rest by fit in steps of
2 (8-10, 6-8, ...), where a Tier 1 job counts 2 points higher (Pittsburgh at 7 sits with Tier 2 jobs at 9); within
a step, years asked 0-2, then not stated, then more; then the freshest first, where a job never counts as older than
the days it has left before its deadline (posted 4 days ago with 1 day left = as urgent as one posted today);
then fit.
"""
from __future__ import annotations

import datetime as dt
import re

STAR = "\u2605"  # ★ in a job's Notes = starred: top of To Apply / jobs.csv, fit shown as 10


def starred(j: dict) -> bool:
    """A ★ anywhere in Notes, or Notes starting with * (easier to type in Excel; saved as ★)."""
    n = str(j.get("notes") or "")
    return STAR in n or n.lstrip().startswith("*")


GROUPS = ("Referral", "Top", "Other")
TIER1_BONUS = 2.0  # inside Tier 1-2, a Tier 1 job sorts as if its fit were this much higher


def effective_age(posted, deadline=None, today=None) -> int:
    """Days since posted, but never more than the days left before the deadline minus one: a job closing tomorrow
    is as urgent as one posted today. A passed deadline is ignored (many stay open); no date at all = 999."""
    today = today or dt.date.today()
    p, d = _date(posted), _date(deadline)
    age = (today - p).days if p else 999
    if d and d >= today:
        age = min(age, max(0, (d - today).days - 1))
    return max(0, age)


def _list(v) -> list:
    return [x.strip() for x in str(v or "").split(",") if x.strip()]


def _num(v):
    try:
        f = float(v)
        return f
    except (TypeError, ValueError):
        return None


def _date(v):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def years_number(v):
    """Years Asked / Years / Requirements in any of their forms -> a number, or None when not stated."""
    if isinstance(v, (int, float)):
        return float(v)
    m = re.match(r"\s*(?:asks\s+)?(\d+(?:\.\d)?)\+?", str(v or ""))
    return float(m.group(1)) if m else None


class ApplyRules:
    def __init__(self, s: dict, watchlist: list):
        from common import Tracker
        self.norm, self.site_key = Tracker._norm_name, Tracker._site_key
        self.referral = [self.norm(x) for x in _list(s.get("apply_referral"))]
        self.top = [self.norm(x) for x in _list(s.get("apply_top"))]
        self.fit_min = _num(s.get("apply_fit_min"))
        if self.fit_min is None:
            self.fit_min = 5.0
        # the company behind a job's link (a Medtronic job filed under 'COV Covidien LP')
        self.sites = {}
        for w in watchlist or []:
            name = str(w.get("company") or "").strip()
            if not name:
                continue
            if w.get("url"):
                self.sites.setdefault(self.site_key(w["url"]), name)
            host = Tracker._feed_host(w)
            if host:
                self.sites.setdefault(self.site_key("https://" + host + "/"), name)

    def _hit(self, names: list, cands: list) -> bool:
        for n in names:
            if not n:
                continue
            rx = re.compile(r"(?<![a-z0-9])" + re.escape(n) + r"(?![a-z0-9])")
            if any(c and (c == n or rx.search(c)) for c in cands):
                return True
        return False

    def group(self, company, link=None) -> str:
        cands = [self.norm(company)]
        if link:
            site = self.sites.get(self.site_key(link))
            if site:
                cands.append(self.norm(site))
        if self._hit(self.referral, cands):
            return "Referral"
        if self._hit(self.top, cands):
            return "Top"
        return "Other"

    def key(self, company, link, tier, years, fit, posted, deadline=None):
        """Sort key: smaller = apply first."""
        g = GROUPS.index(self.group(company, link))
        t = _num(tier)
        block = 0 if t is not None and t <= 2 else 1
        f = _num(fit)
        low = 1 if (f is not None and f < self.fit_min) else 0
        fv = f if f is not None else 5.0
        bonus = TIER1_BONUS if (block == 0 and t == 1) else 0.0
        band = int((min(9.99, fv) + bonus) // 2)  # 8-10 = 4, 6-8 = 3, ...; a Tier 1 job at 8+ = 5, above them all
        y = years_number(years)
        yb = 0 if (y is not None and y <= 2) else (1 if y is None else 2)
        return (block, g, low, -band, 0 if block == 0 else (t if t is not None else 3.5), yb,
                effective_age(posted, deadline), -fv)

    def job_key(self, j: dict):
        """For a tracker job (To Apply / jobs.csv). Starred jobs (a ★ in Notes) come first of all."""
        return (0 if starred(j) else 1,) + self.key(j.get("company"), j.get("link"), j.get("loc_tier"), j.get("years_req"), j.get("fit_score"),
                        j.get("posted") or j.get("date_added"), j.get("deadline"))

    def row_key(self, r: dict):
        """For a New Matches row."""
        return (1,) + self.key(r.get("company"), r.get("link"), r.get("loc_tier"),
                        r.get("years") if r.get("years") not in (None, "") else r.get("requirements"),
                        r.get("fit"), r.get("posted") or r.get("found"))
