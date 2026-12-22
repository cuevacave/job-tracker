"""Small readers shared by the job sites: dates, text, places, and job data embedded in web pages."""
from __future__ import annotations

import datetime as dt
import json
import re

from common import today


def _ts(v):
    try:
        v = float(v)
        return dt.date.fromtimestamp(v / 1000 if v > 1e11 else v)
    except (TypeError, ValueError):
        return None


def _iso(v):
    try:
        return dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _date_any(v):
    if isinstance(v, (int, float)) or (isinstance(v, str) and re.fullmatch(r"\d{10,13}", v)):
        return _ts(v)
    v = re.sub(r"\s+", " ", str(v or "")).strip()
    if not v:
        return None
    d = _iso(v)
    if d:
        return d
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y", "%m/%d/%Y", "%m/%d/%y", "%b %d %Y"):
        try:
            return dt.datetime.strptime(v[:20].strip(" ,"), fmt).date()
        except ValueError:
            continue
    m = re.search(r"(\d+)\+?\s*(day|week|month)s?\s+ago", v, re.I)
    if m:
        n = int(m.group(1)) * {"day": 1, "week": 7, "month": 30}[m.group(2).lower()]
        return today() - dt.timedelta(days=n)
    if re.search(r"\btoday\b|just posted|hours? ago", v, re.I):
        return today()
    if re.search(r"\byesterday\b", v, re.I):
        return today() - dt.timedelta(days=1)
    m = re.search(r"[A-Z][a-z]{2,8} \d{1,2}, \d{4}|\d{1,2}/\d{1,2}/\d{4}", v)
    return _date_any(m.group(0)) if m and m.group(0) != v else None


def _json_blobs(html):
    """JSON data embedded in a page: JSON.parse("...") strings and plain <script> JSON."""
    out = []
    for m in re.finditer(r'JSON\.parse\(\s*("(?:[^"\\]|\\.)*")\s*\)', html):
        try:
            out.append(json.loads(json.loads(m.group(1))))
        except Exception:
            pass
    for m in re.finditer(r"<script[^>]*>\s*(\{.*?\}|\[.*?\])\s*</script>", html, re.S):
        try:
            out.append(json.loads(m.group(1)))
        except Exception:
            pass
    return out


# These read the same public job lists the company's careers site shows. Each scan starts with one unfiltered
# page (the newest postings): if even that reads 0 jobs, the page is saved to app/debug/ for Claude.
def _json_after(html, marker_rx):
    """The JSON value right after a marker like 'phApp.ddo = '."""
    m = re.search(marker_rx, html or "")
    if not m:
        return None
    i = m.end()
    while i < len(html) and html[i] not in "{[":
        i += 1
    try:
        return json.JSONDecoder().raw_decode(html[i:])[0]
    except ValueError:
        return None


def _walk(o):
    yield o
    if isinstance(o, dict):
        for v in o.values():
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)


def _text(h):
    import html as _html
    h = re.sub(r"<[^>]+>", " ", h or "")
    return re.sub(r"\s+", " ", _html.unescape(h)).strip()


def _slug_title(slug):
    return re.sub(r"\s+", " ", slug.replace("-", " ")).strip().title()


def _html_lines(html):
    """HTML description -> text with one line per paragraph / list item (the requirement checks read lines)."""
    t = re.sub(r"(?i)<\s*(br|/p|/li|/div|/h\d|/tr)\s*/?>", "\n", html or "")
    t = re.sub(r"(?i)<\s*li[^>]*>", "\n- ", t)
    t = re.sub(r"<[^>]+>", " ", t)
    import html as _h
    t = _h.unescape(t).replace("\xa0", " ")
    return "\n".join(x for x in (re.sub(r"[ \t]+", " ", ln).strip() for ln in t.splitlines()) if x)


def _clean_loc(loc):
    """'Lakewood, CO, US, 80215' -> 'Lakewood, CO';  'US-MA-Boston' -> 'Boston, MA'."""
    loc = re.sub(r"\s+", " ", str(loc or "")).strip()
    m = re.fullmatch(r"(?:US|USA)-([A-Z]{2})-(.+)", loc)
    if m:
        return f"{m.group(2).strip()}, {m.group(1)}"
    parts = [x.strip() for x in loc.split(",") if x.strip()]
    keep = [x for x in parts if not re.fullmatch(r"\d{5}(-\d{4})?|US|USA|United States( of America)?", x, re.I)]
    return ", ".join(keep[:3]) if keep else loc
