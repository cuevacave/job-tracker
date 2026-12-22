"""JazzHR."""
from __future__ import annotations

import re

from scanner.net import get
from scanner.parse import _text
from scanner.source import posting, Source


def fetch_jazzhr(p, terms):
    """JazzHR boards (xxx.applytojob.com): the whole list; it shows no posted dates."""
    r = get(f"https://{p['sub']}.applytojob.com/apply")
    r.raise_for_status()
    out = {}
    for m in re.finditer(r'<a href="(https?://[^"]*applytojob\.com/apply/([A-Za-z0-9]+)/[^"]*)"[^>]*>(.*?)</a>(.*?)</li>\s*</ul>',
                         r.text, re.S):
        href, jid, title, rest = m.groups()
        lm = re.search(r"fa-map-marker'?\"?></i>\s*([^<]+)", rest)
        out.setdefault(jid, posting(jid, _text(title), _text(lm.group(1)) if lm else "", href.split("?")[0], None))
    return list(out.values())


SOURCE = Source("JazzHR", fetch_jazzhr, whole_list=True, web_page=True)
