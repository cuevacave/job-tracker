"""End-to-end scenarios: each script in tests/scenarios runs in its own Python process against a fresh copy of the
app (fake job sites, test workbooks, and for the board a headless browser). A script passes when it exits cleanly
and reports no FAIL."""
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

SCENARIOS = Path(__file__).resolve().parent / "scenarios"
HAS_BROWSER = importlib.util.find_spec("playwright") is not None
browser = pytest.mark.skipif(not HAS_BROWSER, reason="needs Playwright (pip install playwright; playwright install chromium)")


def run(script, app, *args, timeout=900):
    p = subprocess.run([sys.executable, str(SCENARIOS / script), str(app), *map(str, args)],
                       capture_output=True, text=True, timeout=timeout)
    out = p.stdout + p.stderr
    assert p.returncode == 0, f"{script} exited {p.returncode}:\n{out[-3000:]}"
    assert "FAIL" not in out and "Traceback" not in out, f"{script}:\n{out[-3000:]}"
    return out


def test_fresh_install(fresh_app):
    """A new user's first scan with fake job sites, then the board's basics."""
    run("fresh.py", fresh_app)


def test_first_look_and_catch_up(fresh_app):
    """A company's first scan looks back 60 days; Catch up gets the rest without repeats; long-break record."""
    assert "ALL PASS" in run("catchup.py", fresh_app)


def test_auto_scan_catch_up(fresh_app):
    """auto_scan.py --catchup end to end, starting it from the board, and the daily schedule on/off."""
    assert "ALL PASS" in run("autoscan_cu.py", fresh_app)


def test_clear_undecided(fresh_app):
    """Jobs left undecided move to Skipped through real (fake-site) scans."""
    assert "ALL PASS" in run("clear.py", fresh_app)


@browser
def test_clear_undecided_on_board(fresh_app):
    """The Skipped tab's Cleared filter, the note after clearing, and the clearing settings."""
    run("clear.py", fresh_app)  # sets up the cleared jobs
    assert "ALL PASS" in run("clear_ui.py", fresh_app)


@browser
def test_next_5(fresh_app):
    """Next 5 never skips jobs; the end of the list goes back to the passed-over ones."""
    assert "ALL PASS" in run("next5.py", fresh_app)


@browser
def test_filter_panel(fresh_app):
    """The Order row (Newest / My order / Fewest years), Tier 1-2, Clear filters, More filters, Track."""
    assert "ALL PASS" in run("panel.py", fresh_app)


@browser
def test_scans_section_and_buttons(fresh_app):
    """Settings > Scans (automatic scan switch, Catch up with progress), long-break note, Open posting, My list."""
    assert "ALL PASS" in run("scans_ui.py", fresh_app)


def test_short_window(fresh_app):
    """Deadlines read when a job is found (Medtronic's "2 Jan 2027"), short windows, the apply order (short window
    before top picks), the New Matches Deadline column and the scan's notification."""
    assert "ALL PASS" in run("short_window.py", fresh_app)


@browser
def test_short_window_on_board(fresh_app):
    """The Short window badge, "Closes ..." (red at 3 days or fewer), short-window jobs on top, Due soonest."""
    assert "ALL PASS" in run("short_window_ui.py", fresh_app)


def test_posting_days(fresh_app):
    """How long postings stay open: what counts as closed (and what's only out of view), the typical-days math, the
    "Often closes fast" rules, the first fill from saved link checks, and the daily link check changing no job."""
    assert "ALL PASS" in run("posting_days.py", fresh_app)


@browser
def test_posting_days_on_board(fresh_app):
    """The "Usually open" line and "Often closes fast" badge on New matches and My list, and the Settings table."""
    assert "ALL PASS" in run("posting_days_ui.py", fresh_app)


def test_check_email_preview(fresh_app):
    """Check Email's preview saves nothing and lists what would change; a person's name doesn't match a company."""
    assert "ALL PASS" in run("email_preview.py", fresh_app)


def test_email_matching(fresh_app):
    """Emails go to the right job, or ask; email types and dated rounds; the AI only reads unclear emails, once each."""
    assert "ALL PASS" in run("email_matching.py", fresh_app)


@browser
def test_email_board(fresh_app):
    """The Emails tab: pick the job for an unclear email (guesses or the full list), Wrong job?, and answers remembered
    for the same conversation and recruiter."""
    assert "ALL PASS" in run("email_board.py", fresh_app, "ui")


def test_email_lookback(fresh_app):
    """Check Email's one-time look further back: older confirmations add those applications, never onto a same-title
    posting with another requisition ID or posted later; waiting emails get them as guesses."""
    assert "ALL PASS" in run("email_lookback.py", fresh_app)


def test_ai_guard(fresh_app):
    """The AI isn't loaded without room in memory and stops when the Mac runs short; Check Email and scans take turns."""
    assert "ALL PASS" in run("ai_guard.py", fresh_app)


@pytest.mark.parametrize("script", ["site_check.py", "coverage_check.py"])
def test_check_tools_start(fresh_app, script):
    """Site Check and Coverage Check still start (they import watcher and common). A company name that isn't on the
    Watchlist keeps them offline."""
    p = subprocess.run([sys.executable, script, "no-such-company"], cwd=fresh_app, capture_output=True, text=True,
                       timeout=120)
    out = p.stdout + p.stderr
    assert p.returncode == 0 and "Traceback" not in out, out[-3000:]
    assert "Nothing in your tracker was changed" in out, out[-3000:]


def test_kept_texts(fresh_app):
    """Posting text kept for every decision, keyed like decisions.csv; backfill from cache, workbook, saved_postings."""
    assert "ALL PASS" in run("kept_texts.py", fresh_app)


@browser
def test_kept_texts_on_board(fresh_app):
    """The Skipped tab's "Posting text kept for X of Y" line, and a card whose cache entry is gone."""
    assert "ALL PASS" in run("kept_texts.py", fresh_app, "ui")


def test_unsorted_reads(fresh_app):
    """Newest-first reads that stopped too early: a Workday board made of two date-ordered lists, a read cut short,
    and Apple pages that read as fewer than 15 jobs."""
    assert "ALL PASS" in run("unsorted_reads.py", fresh_app)


@browser
def test_email_missing(fresh_app):
    """Emails about applications the tracker lacks, or has without a title."""
    assert "ALL PASS" in run("email_missing.py", fresh_app, "ui")
