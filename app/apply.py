"""The one apply order, used everywhere: My list, the To Apply tab, New Matches' "My order" view, the daily link check
of your top jobs, and jobs.csv's Apply Rank (what the Resume Builder goes by).
  0. short-window jobs without a resume yet (deadline at most "Watch: short window (days)" after posting, and not
     passed), soonest deadline first
  1. top picks (a ★ in Notes)
  2. then Fit, in whole points: 9.x before 8.x
  3. within the same point, the freshest first: a job never counts as older than the days it has left before its
     deadline (posted 4 days ago with 1 day left = as urgent as one posted today)
  4. then the exact Fit
Location tier, company group (Referral / Top / Other) and years asked are not part of the order: use the filters, or
make the jobs you care about top picks. Groups still come from "Apply: referral companies" / "Apply: top companies"
(the Group filter and jobs.csv's Apply Group).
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


def effective_age(posted, deadline=None, today=None) -> int:
    """Days since posted, but never more than the days left before the deadline minus one: a job closing tomorrow
    is as urgent as one posted today. A passed deadline is ignored (many stay open); no date at all = 999."""
    today = today or dt.date.today()
    p, d = _date(posted), _date(deadline)
    age = (today - p).days if p else 999
    if d and d >= today:
        age = min(age, max(0, (d - today).days - 1))
    return max(0, age)


def short_window(posted, deadline, days, today=None) -> bool:
    """The posting gives days or fewer between posting and its deadline, and the deadline hasn't passed."""
    p, d = _date(posted), _date(deadline)
    if not (p and d) or not days or days <= 0:
        return False
    return d >= (today or dt.date.today()) and (d - p).days <= days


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
        self.short_days = _num(s.get("watch_short_window"))
        self.short_days = 7 if self.short_days is None else self.short_days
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
        """Sort key: smaller = apply first. (company, link, tier and years are no longer used; kept so callers don't
        change.)"""
        f = _num(fit)
        fv = f if f is not None else 5.0  # no Fit (no keywords yet): the middle
        return (-int(min(10.0, max(0.0, fv))), effective_age(posted, deadline), -fv)

    def is_short(self, posted, deadline) -> bool:
        return short_window(posted, deadline, self.short_days)

    def _first(self, short: bool, deadline, star: bool) -> tuple:
        """Where a job goes before the rest of the order: short window first (soonest deadline on top), then top
        picks, then everything else."""
        if short:
            return (0, _date(deadline).toordinal())
        return (1 if star else 2, 0)

    def job_key(self, j: dict):
        """For a tracker job (To Apply / jobs.csv): short-window jobs without a resume first, then top picks (a ★ in
        Notes), then the rest."""
        short = not j.get("resume") and self.is_short(j.get("posted") or j.get("date_added"), j.get("deadline"))
        return self._first(short, j.get("deadline"), starred(j)) + self.key(j.get("company"), j.get("link"), j.get("loc_tier"), j.get("years_req"), j.get("fit_score"),
                        j.get("posted") or j.get("date_added"), j.get("deadline"))

    def row_key(self, r: dict):
        """For a New Matches row: short-window jobs first."""
        short = self.is_short(r.get("posted") or r.get("found"), r.get("deadline"))
        return self._first(short, r.get("deadline"), False) + self.key(r.get("company"), r.get("link"), r.get("loc_tier"),
                        r.get("years") if r.get("years") not in (None, "") else r.get("requirements"),
                        r.get("fit"), r.get("posted") or r.get("found"))
