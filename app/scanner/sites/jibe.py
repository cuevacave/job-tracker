"""Jibe career sites."""
from __future__ import annotations

import time

from common import today
from scanner.net import BOARD_SIZE, CTX, get
from scanner.parse import _date_any, _html_lines
from scanner.source import posting, Source


def fetch_jibe(p, terms):
    """Jibe career sites (e.g. careers.jhuapl.edu): a JSON feed of the whole board, newest first, back to your window.
    The feed carries each job's full text, so the requirement checks don't need to open the pages."""
    out = []
    for page in range(1, 31):  # 100 per page
        r = get(f"https://{p['host']}/api/jobs", params={"page": page, "limit": 100, "sortBy": "posted_date",
                                                         "descending": "true", "internal": "false"})
        r.raise_for_status()
        data = r.json() or {}
        if page == 1:
            BOARD_SIZE["Jibe"] = int(data.get("totalCount") or 0) or None
        rows = [x.get("data", x) for x in data.get("jobs") or []]
        for j in rows:
            loc = j.get("full_location") or ", ".join(x for x in (j.get("city"), j.get("state")) if x)
            if j.get("country") and j.get("country") not in ("United States", "US", "USA"):
                loc = f"{loc}, {j['country']}"
            desc = "\n".join(_html_lines(j.get(k)) for k in ("description", "responsibilities", "qualifications")
                             if j.get(k))
            slug = j.get("slug") or j.get("req_id")
            out.append(posting(slug, j.get("title"), loc, f"https://{p['host']}/jobs/{slug}?lang=en-us",
                          _date_any(str(j.get("posted_date") or "")[:10]), text=desc))
        dates = [x["posted"] for x in out[-len(rows):] if x.get("posted")] if rows else []
        if len(rows) < 100 or (dates and all((today() - d).days > CTX.window_days for d in dates)):
            break
        time.sleep(0.4)
    return out


SOURCE = Source("Jibe", fetch_jibe, whole_list=True)
