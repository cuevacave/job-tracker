"""Oracle recruiting sites."""
from __future__ import annotations

from scanner.net import _paged, BOARD_SIZE, get
from scanner.parse import _clean_loc, _date_any
from scanner.source import posting, Source


def fetch_oracle(p, terms):
    host, site = p["host"], p["site"]
    ui = p.get("ui") or "/hcmUI/CandidateExperience/en/sites"

    def page(term, n):
        finder = f"findReqs;siteNumber={site},limit=25,offset={n * 25},sortBy=POSTING_DATES_DESC"
        if term:
            finder += f',keyword="{term}"'
        r = get(f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions",
                params={"onlyData": "true", "expand": "requisitionList.secondaryLocations", "finder": finder})
        r.raise_for_status()
        items = (r.json() or {}).get("items") or []
        reqs = (items[0].get("requisitionList") if items else None) or []
        if not term and items and items[0].get("TotalJobsCount"):
            BOARD_SIZE.setdefault("Oracle", int(items[0]["TotalJobsCount"]))
        posts = []
        for j in reqs:
            locs = [j.get("PrimaryLocation")] + [x.get("Name") for x in (j.get("secondaryLocations") or [])]
            posts.append(posting(j.get("Id"), j.get("Title"), "; ".join(_clean_loc(l) for l in locs[:3] if l),
                            f"https://{host}{ui}/{site}/job/{j.get('Id')}", _date_any(j.get("PostedDate"))))
        return r.text, posts
    return _paged("Oracle", terms, page, 25, max_pages=20)


SOURCE = Source("Oracle", fetch_oracle, web_page=True)
