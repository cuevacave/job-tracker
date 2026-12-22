"""What every source of jobs has in common: the shape of a posting, and the facts the scan needs about the source."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional


def posting(id_, title, loc, link, posted, text=None, detail=None):
    """One job, in the shape every source returns: posted = a date or None; text = its full description when the
    source already has it (the scan then doesn't open the page); detail = a feed with more about it (Workday)."""
    return {"id": str(id_), "title": (title or "").strip(), "location": (loc or "").strip(), "link": link,
            "posted": posted, "text": text, "detail": detail}


@dataclass(frozen=True)
class Source:
    """A source of jobs. fetch(params, search terms) -> [posting(...)]"""
    name: str
    fetch: Optional[Callable] = None
    whole_list: bool = False     # one read hands over every open job, so its length is the company's size
    web_page: bool = False       # read from pages or feeds that can change or block: 0 jobs is worth a look
    weekly_search: bool = False  # newest-first every day; the keyword searches on top only once a week
    all_terms: bool = False      # searches all your keywords (others: the first SEARCH_TERMS_MAX)
    checks_order: bool = False   # reports whether a board is one newest-first list (net.ORDER)
    at_once: int = 2             # companies on this system read at the same time, at most
    locate: Optional[Callable] = None  # posting -> its real places, when the list only says "3 Locations"
