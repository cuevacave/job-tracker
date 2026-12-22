"""amazon.jobs."""
from __future__ import annotations

import time

from common import today
from scanner.net import BOARD_SIZE, CTX, get
from scanner.parse import _date_any, _html_lines
from scanner.source import posting, Source


def fetch_amazon(p, terms):
    """amazon.jobs: its search feed, US jobs newest first, back to your scan window (full job text included)."""
    out = []
    for page in range(60):  # x 100
        r = get("https://www.amazon.jobs/en/search.json",
                params={"base_query": "", "loc_query": "United States", "country": "USA", "sort": "recent",
                        "result_limit": 100, "offset": page * 100})
        r.raise_for_status()
        data = r.json() or {}
        if page == 0:
            BOARD_SIZE["Amazon"] = int(data.get("hits") or 0) or None
        rows = data.get("jobs") or []
        for j in rows:
            loc = j.get("normalized_location") or ", ".join(x for x in (j.get("city"), j.get("state")) if x)
            desc = "\n".join(_html_lines(j.get(k)) for k in ("description", "basic_qualifications",
                                                               "preferred_qualifications") if j.get(k))
            out.append(posting(j.get("id_icims") or j.get("id"), j.get("title"), str(loc).replace(", USA", ""),
                          "https://www.amazon.jobs" + str(j.get("job_path") or ""), _date_any(j.get("posted_date")),
                          text=desc))
        dates = [x["posted"] for x in out[-len(rows):] if x.get("posted")] if rows else []
        if len(rows) < 100 or (dates and all((today() - d).days > CTX.window_days for d in dates)):
            break
        time.sleep(0.4)
    return out


SOURCE = Source("Amazon", fetch_amazon)
