"""Shared test setup: each test gets its own copy of the app and the starter workbook, so nothing touches a real
tracker and tests can't affect each other."""
import shutil
from pathlib import Path

import openpyxl
import pytest

ROOT = Path(__file__).resolve().parents[1]
STATE_FILES = ("review_pending.json", "decisions.csv", "autoclear.json", "watch_state.json", "auto_scan.json",
               "auto_scan.lock", "state.json", "desc_cache.json", "places.json", "decision_texts.jsonl.gz",
               "posting_days.json", "email_ai.jsonl", "check_email.lock", "email_review.json")


@pytest.fixture
def fresh_app(tmp_path):
    """A copy of app/ and the starter Job_Tracker.xlsx in a temp folder: home set to Pittsburgh, the first 5
    Watchlist companies active, no saved state. Returns the copy's app folder."""
    dest = tmp_path / "Job Tracker"
    shutil.copytree(ROOT / "app", dest / "app", ignore=shutil.ignore_patterns(".venv", "__pycache__", "backups", "debug"))
    shutil.copy(ROOT / "Job_Tracker.xlsx", dest / "Job_Tracker.xlsx")
    for name in STATE_FILES:
        (dest / "app" / name).unlink(missing_ok=True)
    wb = openpyxl.load_workbook(dest / "Job_Tracker.xlsx")
    ws = wb["Watchlist"]
    for r in range(2, 7):
        ws.cell(r, 4).value = "Yes"
    for row in wb["Settings"].iter_rows(min_row=1, max_col=2):
        if row[0].value and str(row[0].value).startswith("Home"):
            row[1].value = "Pittsburgh, PA"
    wb.save(dest / "Job_Tracker.xlsx")
    return dest / "app"
