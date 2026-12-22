"""Which hiring system does a careers link use? (detect: from the link itself; discover: by opening the page.)"""
from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

import requests

from scanner.net import H, hget


def detect(url: str):
    """Return (system, params) from a careers/job-board link, or (None, {})."""
    u = urlparse(url.strip())
    host, q = u.netloc.lower(), parse_qs(u.query)
    parts = [p for p in u.path.split("/") if p]
    if host.endswith("applytojob.com"):
        return "JazzHR", {"sub": host.split(".")[0]}
    if host.endswith("applicantstack.com"):
        return "ApplicantStack", {"host": u.netloc}
    if host.endswith("amazon.jobs"):
        return "Amazon", {}
    if host.endswith("daed.com"):
        return "Daedalus", {}
    if "myworkdayjobs.com" in host:
        site = [p for p in parts if not re.fullmatch(r"[a-z]{2}-[A-Z]{2}", p) and p not in ("job", "jobs")]
        if site:
            return "Workday", {"host": u.netloc, "tenant": host.split(".")[0], "site": site[0]}
    if "greenhouse.io" in host:
        board = (q.get("for") or [None])[0] or (parts[0] if parts and parts[0] not in ("embed", "v1") else None)
        if board:
            return "Greenhouse", {"board": board}
    if "lever.co" in host and parts:
        return "Lever", {"company": parts[0], "eu": ".eu." in host}
    if "ashbyhq.com" in host and parts:
        return "Ashby", {"org": parts[0]}
    if "smartrecruiters.com" in host and parts:
        return "SmartRecruiters", {"company": parts[0]}
    if "eightfold.ai" in host:
        return "Eightfold", {"host": u.netloc, "domain": (q.get("domain") or [host.split(".")[0] + ".com"])[0]}
    if "myworkdaysite.com" in host and "recruiting" in parts:
        i = parts.index("recruiting")  # wd5.myworkdaysite.com/recruiting/<company>/<site>/...
        if len(parts) > i + 2:
            return "Workday", {"host": u.netloc, "tenant": parts[i + 1], "site": parts[i + 2], "mws": True}
    if host == "jobs.arup.com":
        # a list page (e.g. /page/americas-region-3, /latest-jobs) is read as given; anything else -> the Americas list
        # a list page is read as given (a saved search /jobs/search/123 is best: it has every result);
        # anything else -> the full latest-jobs list
        path = re.sub(r"/page\d+/?$", "", u.path.rstrip("/"))
        listing = path if re.match(r"/(jobs/search/\d+|page/|latest-jobs|landing-?pages)", path) else "/latest-jobs"
        return "Arup", {"path": listing}
    if host.endswith(".bamboohr.com"):
        return "BambooHR", {"sub": host.split(".")[0]}
    if host.endswith(".breezy.hr") and host.split(".")[0] not in ("www", "app", "help"):
        return "Breezy", {"sub": host.split(".")[0]}
    if host == "ats.rippling.com" and parts:
        return "Rippling", {"slug": parts[0]}
    if "paylocity.com" in host:
        m = re.search(r"/jobs/all/([0-9a-f-]{36})", u.path, re.I)
        if m:
            return "Paylocity", {"guid": m.group(1).lower()}
    if host.endswith(".icims.com"):
        return "iCIMS", {"host": u.netloc}
    m = re.search(r"(/(?:hcmUI/CandidateExperience/)?[a-z]{2}(?:-[A-Za-z]{2})?/sites)/(CX(?:_\w+)?)(?![\w])", u.path)
    if m:
        return "Oracle", {"host": u.netloc, "site": m.group(2), "ui": m.group(1)}
    if host.endswith("jobs.apple.com"):
        return "Apple", {}
    if host in ("careers.google.com", "www.google.com", "google.com") and (host.startswith("careers") or "careers" in u.path):
        return "Google", {}
    return None, {}


EMBED = [
    (r"https?://[\w.-]+\.myworkdayjobs\.com/[^\s\"'<>\\]+", None),
    (r"(?:boards|job-boards|boards-api)\.greenhouse\.io/(?:embed/job_board(?:/js)?\?for=|v1/boards/)?([\w-]+)", "Greenhouse"),
    (r"jobs\.(?:eu\.)?lever\.co/([\w.-]+)", "Lever"),
    (r"jobs\.ashbyhq\.com/([\w.%-]+)", "Ashby"),
    (r"(?:jobs|careers)\.smartrecruiters\.com/([\w-]+)", "SmartRecruiters"),
]


def discover(url: str):
    """A plain company careers page: find the hiring system it uses. Returns (system, params, note)."""
    u = urlparse(url)
    try:
        r = hget(url, allow_redirects=True)
        html = r.text or ""
    except Exception as e:
        return None, {}, f"couldn't open the page ({type(e).__name__})"
    sysname, params = detect(r.url or url)  # redirected straight to a job board?
    if sysname:
        return sysname, params, ""
    for rx, kind in EMBED:
        m = re.search(rx, html, re.I)
        if not m:
            continue
        if kind is None:
            sysname, params = detect(m.group(0))
        else:
            name = m.group(1)
            if name.lower() in ("embed", "v1", "jobs", "js"):
                continue
            key = {"Greenhouse": "board", "Lever": "company", "SmartRecruiters": "company", "Ashby": "org"}[kind]
            sysname, params = kind, {key: name}
        if sysname:
            return sysname, params, ""
    found = page_system(u, html)
    if found:
        return found[0], found[1], ""
    if "career4.successfactors.com" in u.netloc or "careers?company=" in url:
        return None, {}, ("this is SuccessFactors' old-style portal; look for the company's newer careers site "
                          "(open a job there, click Apply, and use that page's link)")
    # Eightfold career sites live on the company's own domain: probe their job feed. The feed's 'domain' is often
    # not the site's own (jobs.northropgrumman.com uses domain=ngc.com), so read it from the page when it says.
    pm = re.search(r"[?&](?:amp;)?domain=([a-z0-9-]+(?:\.[a-z0-9-]+)+)", html, re.I) or \
        re.search(r'"domain"\s*:\s*"([a-z0-9-]+(?:\.[a-z0-9-]+)+)"', html, re.I)
    domain = (parse_qs(u.query).get("domain") or [pm.group(1).lower() if pm else
                                                   ".".join(u.netloc.lower().split(".")[-2:])])[0]
    for params in ({"domain": domain, "num": 1}, {"domain": domain, "start": 0, "num": 1, "query": ""}):
        try:
            r = requests.get(f"https://{u.netloc}/api/apply/v2/jobs", params=params,
                             headers={**H, "Accept": "application/json"}, timeout=15)
            data = r.json() if r.status_code == 200 else {}
            if isinstance(data, dict) and ("positions" in data or "count" in data):
                return "Eightfold", {"host": u.netloc, "domain": domain}, ""
        except Exception:
            pass
    try:  # the newer Eightfold feed
        r = requests.get(f"https://{u.netloc}/api/pcsx/search", params={"domain": domain, "query": "", "location": "",
                         "start": 0}, headers={**H, "Accept": "application/json"}, timeout=15)
        data = (r.json() or {}).get("data") if r.status_code == 200 else None
        if isinstance(data, dict) and isinstance(data.get("positions"), list):
            return "Eightfold", {"host": u.netloc, "domain": domain}, ""
    except Exception:
        pass
    if re.search(r"eightfold", html, re.I) or re.search(r"/careers/job/\d+", url):
        return "Eightfold", {"host": u.netloc, "domain": domain}, ""
    return None, {}, "couldn't tell which hiring system this careers page uses"


def _sf_prefix(path):
    """jobs.teradyne.com/Teradyne/job/... -> '/Teradyne' (a SuccessFactors site with a brand folder)."""
    parts = [p for p in path.split("/") if p]
    for i, p in enumerate(parts):
        if p.lower() in ("job", "search", "go", "content", "viewalljobs"):
            return "".join("/" + x for x in parts[:i])
    return ""


def _phenom_loc(path):
    parts = [p for p in path.split("/") if p]
    if len(parts) >= 2 and re.fullmatch(r"[a-z]{2,6}", parts[0]) and re.fullmatch(r"[a-z]{2}(?:[_-][a-z]{2})?", parts[1]):
        return f"/{parts[0]}/{parts[1]}"
    if parts and re.fullmatch(r"[a-z]{2}(?:[_-][a-z]{2})?", parts[0]):
        return f"/{parts[0]}"
    return ""


def page_system(u, html):
    """Hiring systems recognized from a page's own code (company-branded career sites)."""
    m = re.search(r"/Recruiting/Jobs/All/([0-9a-fA-F-]{36})", html)
    if m:
        return "Paylocity", {"guid": m.group(1).lower()}
    m = re.search(r'data-ajax-url="(/(?:[a-z]{2}(?:-[a-z]{2})?/)?search-jobs/results)"', html)
    if m or re.search(r"tbcdn\.talentbrew|radancy", html, re.I) and "/search-jobs" in html:
        return "Radancy", {"host": u.netloc, "path": m.group(1) if m else "/search-jobs/results"}
    if re.search(r"jibecdn|jibeapply|window\._jibe|\bJIBE\b", html) and "/jobs" in (u.path or "/jobs"):
        return "Jibe", {"host": u.netloc}
    if re.search(r"phApp\.ddo|phenompeople", html):
        # keep any filter from the link (e.g. ?qcountry=United States of America) for every search
        return "Phenom", {"host": u.netloc, "loc": _phenom_loc(u.path), "q": u.query or ""}
    if re.search(r"rmkcdn\.successfactors|jobTitle-link|careersite[_-]?sf|j2w\.|successfactors\.com/careers", html, re.I) \
            and "career4.successfactors.com" not in u.netloc:
        return "SuccessFactors", {"host": u.netloc, "prefix": _sf_prefix(u.path)}
    m = re.search(r"(/(?:hcmUI/CandidateExperience/)?[a-z]{2}(?:-[A-Za-z]{2})?/sites)/(CX(?:_\w+)?)(?![\w])", html) \
        or re.search(r"siteNumber[\"'=:\s]+(CX_\w+)", html)
    if m:
        site = m.group(m.lastindex)
        ui = m.group(1) if m.lastindex == 2 else "/hcmUI/CandidateExperience/en/sites"
        return "Oracle", {"host": u.netloc, "site": site, "ui": ui}
    m = re.search(r"https?://([\w-]+\.icims\.com)", html)
    if m and not m.group(1).startswith(("www.", "cdn")):
        return "iCIMS", {"host": m.group(1)}
    m = re.search(r"https?://([\w-]+)\.bamboohr\.com", html)
    if m and m.group(1) not in ("www", "static", "resources"):
        return "BambooHR", {"sub": m.group(1)}
    m = re.search(r"ats\.rippling\.com/([\w-]+)", html)
    if m:
        return "Rippling", {"slug": m.group(1)}
    m = re.search(r"https?://([\w-]+)\.breezy\.hr", html)
    if m and m.group(1) not in ("www", "app", "help", "assets"):
        return "Breezy", {"sub": m.group(1)}
    return None
