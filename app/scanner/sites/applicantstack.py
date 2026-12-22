"""ApplicantStack."""
from __future__ import annotations

import re

from scanner.net import get
from scanner.parse import _text
from scanner.source import posting, Source


def fetch_applicantstack(p, terms):
    """ApplicantStack boards (xxx.applicantstack.com/x/openings): the whole table; no posted dates."""
    r = get(f"https://{p['host']}/x/openings")
    r.raise_for_status()
    out = {}
    for m in re.finditer(r"<tr[^>]*>(.*?)</tr>", r.text, re.S):
        cells = re.findall(r"<td[^>]*>(.*?)</td>", m.group(1), re.S)
        lm = re.search(r'href="([^"]*/x/detail/([^"/?]+)[^"]*)"', m.group(1))
        if not lm or len(cells) < 3:
            continue
        href, jid = lm.groups()
        link = href if href.startswith("http") else f"https://{p['host']}{href if href.startswith('/') else '/' + href}"
        out.setdefault(jid, posting(jid, _text(cells[0]), _text(cells[2]), link, None))
    return list(out.values())


SOURCE = Source("ApplicantStack", fetch_applicantstack, whole_list=True, web_page=True)
