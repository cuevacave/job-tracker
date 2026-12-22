---
name: install-mac
description: Install the committed app code from this clone into the user's installed Job Tracker folder, safely, with a drift check and a backup. Use after a commit that changes the app, or when the user types /install-mac.
---

# Install into my Job Tracker folder

My folder's path is in CLAUDE.local.md (~/Desktop/Job Grind 2025/Job Tracker). Install only committed code: if the clone has uncommitted changes to app files, stop and say so. Call the commit being installed NEW.

a. **Stop if a scan is running or Excel is open.** Stop if `app/auto_scan.lock` exists in my folder, or if `~$Job_Tracker.xlsx` exists there. Tell me which, and wait.

b. **Drift check.** `app/installed_from.txt` in my folder records the commit last installed (call it OLD). If the file is missing, use e4f02d3. Every file you're about to replace must match either OLD's version (`git show OLD:<path>`) or NEW's version. If one doesn't, it was changed on my Mac outside git: stop and show me the difference (`diff` against both versions). Install nothing.

c. **Back up** the files you'll replace into `app/backups/code_before_<what>_<date>` in my folder (`<what>` = a short name for the change, `<date>` = YYYYMMDD-HHMM). Keep their folder layout.

d. **Copy** what Install Update.command copies: `app/*.py`, `app/scanner/` (its `.py` files and `sites/*.py`), `app/web/*`, `app/requirements.txt`. Remove a `.py` file from `app/scanner/` in my folder only if NEW no longer has it (it's in the backup). Also copy any `.command` file that changed between OLD and NEW, and keep it executable (`chmod +x`). Copy nothing else: never my workbook, state files, jobs.csv, Postings or logs. Then write NEW's full hash to `app/installed_from.txt`.
   - If `app/requirements.txt` changed, tell me; installing new libraries is a separate step I have to OK.

e. **Check** that the Python compiles (`app/.venv/bin/python -m py_compile` on each copied .py), and that My Job Board serves its page. If it's running, request `/` and `/api/status` on its port. If it isn't, start `review.py` briefly on a spare port only if that changes nothing, otherwise say you couldn't check. Tell me whether I need to restart My Job Board (it must be restarted whenever any `app/*.py` or `app/web/*` file it loads changed).

Finish with a short plain-English report: what was installed, the backup folder, and anything I need to do.
