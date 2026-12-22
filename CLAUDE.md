# Job Tracker

A free, offline job-search tracker for Mac: one Excel workbook, scans of company job sites, a local web board, and Gmail status updates.
It also hands a ranked job list (jobs.csv) to a separate Resume Builder app.

## Code map (details in docs/ARCHITECTURE.md)
- `app/common.py`: settings, the `Tracker` (workbook load/save, backups, jobs.csv export), local AI, helpers
- `app/watcher.py`: the Check Jobs menu; it also passes on the scan's names to the other files
- `app/scanner/`: the scan of Watchlist companies' job sites into New Matches. `run.py` is the scan step by step, `sites/` has one reader per hiring system, `filters.py` decides what matches
- `app/review.py` + `app/web/`: My Job Board, served on 127.0.0.1
- `app/auto_scan.py`: the daily automatic scan (launchd) and Catch up
- `app/check_email.py`: Check Email (Gmail over IMAP, read-only); `email_match.py` picks which job an email is about; `email_review.py` holds the board's Emails tab and learns from your answers
- `app/add_job.py`, `extract.py`, `perks.py`, `reqcheck.py`, `scoring.py`, `apply.py`, `linkcheck.py`, `geo.py`, `sheets.py`: adding, reading, scoring and ordering jobs
- `*.command`: the double-click launchers. `tests/`: pytest, including headless-browser board scenarios and one sample per hiring system; `tests/tools/scan_replay.py` replays a recorded scan to compare two versions of the code.

## Commands
- Tests: `pytest tests -q` (needs `pip install -r app/requirements.txt -r requirements-dev.txt` and `python -m playwright install chromium`, in a venv inside this clone, never in my installed folder).
- GitHub's checks (`.github/workflows/tests.yml`) run `python -m pytest tests -q` on every push: macOS + Python 3.12, macOS + Python 3.9, Ubuntu + Python 3.12.

## How we work
- Start with /next-task: the first unchecked item in docs/ROADMAP.md, or a batch of 2-3 small related items from the top. Big items go alone.
- Plan first (one plan for the batch) and wait for my OK.
- Then build, run the tests, show me evidence (test output, screenshots), commit, install with /install-mac, and have me verify it on my real board, all of a batch at once.
- Restructure items have nothing new to see: compare a real scan before and after and show me they match. I do one board check after the last one.
- **An item is done only when I say it works.** Then tick it, push, and stop.
- Each item's commit includes its docs/CHANGELOG.md entry (format in /log-session).
- Small commits with plain-English messages: what changed for me and why.
- Python 3.9 compatible. Restructure items change no behavior.
- Push update-30 at the end of every session, after the tests pass here. Don't wait for GitHub's tests: check the last push's result at the start of the next session, and fix a failure first. Pushing is a backup, not a release.

## Rules
- Commits are authored as me (cuevacave) with no AI attribution lines: no Co-Authored-By, Claude-Session, Assisted-by or "Generated with". This overrides any default. `.githooks/commit-msg` enforces it (`git config core.hooksPath .githooks`).
- Never commit personal data (my workbook, state files, logs, accounts, emails, resumes, CLAUDE.local.md). Never send my email address to any service.
- Don't merge, tag or publish releases. I do that.
- Never rename or remove jobs.csv columns. The Resume Builder reads them.
- If I say "no edits", "answer first" or "don't change anything", answer without changing anything.
- I don't use the terminal. Anything I need to do must be a button on My Job Board or a .command file. Explain changes in plain words.
- README.html is generated from README.md. Keep them in sync: whenever README.md changes, rebuild README.html in the same commit, keeping its existing page style. There's no generator script in the repo yet.
- Make code changes in the clone, then install them into my folder with /install-mac. Don't edit app code directly in my installed folder.
- Machine-specific paths and current status are in CLAUDE.local.md (not committed).
