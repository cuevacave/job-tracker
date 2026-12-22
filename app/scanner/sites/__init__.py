"""One reader per hiring system. To add one: write its module with a SOURCE, list it here, and teach detect.py its links."""
from __future__ import annotations

from scanner.sites import (amazon, apple, applicantstack, arup, ashby, bamboohr, breezy, daedalus, eightfold, google,
                           greenhouse, icims, jazzhr, jibe, lever, oracle, paylocity, phenom, radancy, rippling,
                           smartrecruiters, successfactors, workday)

SOURCES = {m.SOURCE.name: m.SOURCE for m in (
    apple, google, workday, greenhouse, lever, ashby, smartrecruiters, eightfold, jibe, amazon, radancy, jazzhr,
    applicantstack, daedalus, successfactors, phenom, icims, oracle, bamboohr, rippling, paylocity, breezy, arup)}
FETCH = {name: source.fetch for name, source in SOURCES.items()}  # the reader the scan calls for each system
