"""Daedalus (daed.com)."""
from __future__ import annotations

import re

from scanner.net import get
from scanner.parse import _text
from scanner.source import posting, Source


def fetch_daedalus(p, terms):
    """daed.com/employment: a short list of openings, all in Pittsburgh."""
    r = get("https://daed.com/employment")
    r.raise_for_status()
    out = {}
    for href, jid, title in re.findall(r'<a class="opportunity-title" href="(/employment/(\d+))">(.*?)</a>', r.text, re.S):
        out.setdefault(jid, posting(jid, _text(title), "Pittsburgh, PA", f"https://daed.com{href}", None))
    return list(out.values())


SOURCE = Source("Daedalus", fetch_daedalus, whole_list=True, web_page=True)
