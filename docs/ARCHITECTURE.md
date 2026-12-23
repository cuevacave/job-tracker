# How Job Tracker fits together (update-30)

Everything runs on the user's Mac. The user never uses a terminal. Each tool is a double-click `.command` file (or a button on My Job Board) that runs a Python script in `app/` with `app/.venv/bin/python`. Python must stay 3.9-compatible (the Mac's built-in Python).

```
Watchlist companies ──scan──> New Matches ──decide (board or Excel)──> To Apply ──> Applied ──> Closed
        scanner/                workbook        review.py / watcher.py       │
                                                                             └─> jobs.csv ──> Resume Builder
Gmail ──Check Email──> status updates, Activity Log, Needs Review            <── resume_log.csv
```

## The workbook (source of truth)
`Job_Tracker.xlsx` in the folder root. Tabs: To Apply, New Matches, Applied, Closed, Interesting, Needs Review, Activity Log, Watchlist, Settings, Areas.
- **`common.Tracker`** loads every job tab into a list of dicts (column ↔ key mapping in `common.py`), and reads Settings (`read_settings`) and Areas.
  - `Tracker.save()` normalizes each job (location tier, track, role type, company priority, years required), archives Expired/Skipped jobs untouched for 60+ days to `app/archive.csv`, routes each job to its tab (`tab_for`), and rewrites the sheets through **`sheets.py`** (layout, formulas, formatting).
  - It makes a timestamped backup in `app/backups/` first (`prune_backups` keeps them in check), then exports jobs.csv.
- Nothing writes the workbook while Excel has it open: `wait_for_excel_closed` looks for the `~$Job_Tracker.xlsx` lock file.
- `upgrade.py` applies a new layout (new columns, tabs and settings) to an existing workbook. `make_workbook.py` builds a fresh empty one. `Job_Tracker.xlsx` in the repo is that empty template.

## Scoring and ordering
- **`extract.py`** reads a posting (from a link or pasted text) into fields.
- **`perks.py`** finds perks, office days and the application deadline in the description.
- **`reqcheck.py`** finds years of experience, degree fields and required skills.
- **`geo.py`** places locations (Home / Area / Region / Remote / Elsewhere, using `places.json`).
- **`scoring.py`** computes Fit and Priority. The optional local AI (Ollama, `common.AI`) helps with fit and extraction, and everything works without it. `common.AI` has a memory guard: it loads the model only if it fits with 2.5 GB to spare (`mac_memory`), unloads it when macOS runs short, and unloads it at the end.
- **`apply.py`** is the one apply order used everywhere: My list, the To Apply tab, New Matches' "My order", and jobs.csv's Apply Rank. Short-window jobs without a resume come first (deadline at most "Watch: short window (days)" after posting, soonest first), then starred jobs (★ in Notes).

## The scans
- **Check Jobs** (`Check Jobs.command` → `watcher.py main()` → `scanner/run.py run()`). `watcher.py` is the menu, and passes the scan's names on to the rest of the app. The scan is in `app/scanner/`:

  | File | What |
  |---|---|
  | `run.py` | The scan: `run()` calls the steps of `Scan` in order (load, choose, read, check descriptions, logs, results, save) |
  | `source.py` | `posting()`, the one shape every source returns, and `Source`, the facts the scan needs about a source |
  | `sites/` | One module per hiring system, each with its reader and its `SOURCE`; `FETCH` and `SOURCES` list them |
  | `detect.py` | Which hiring system a careers link uses |
  | `filters.py` | Title, senior, location, area and Max Tier rules |
  | `postings.py` | Descriptions, deadlines, pay and requirement checks |
  | `new_matches.py` | The list's order and columns, folding copies, recheck, adding marked jobs |
  | `records.py` | `watch_state.json`, `desc_cache.json`, and the lists in `app/debug` |
  | `net.py`, `parse.py` | Requests, time limits and paging; dates, text and data embedded in pages |

  To fake something in a test, replace it where it's used (`scanner.postings.fetch_descriptions`), not on `watcher`.
  - For each active Watchlist row, `detect`/`discover` works out the hiring system behind the careers link.
  - The system's reader in `scanner/sites/` reads its public job feed. There are readers for Workday, Greenhouse, Lever, Ashby, SmartRecruiters, Eightfold (several feed versions), SuccessFactors, Phenom, iCIMS, Oracle, Jibe, Radancy, BambooHR, Rippling, Breezy, Paylocity and others, plus custom readers for Apple, Google, Amazon and Arup.
  - Several companies are read in parallel threads (`PARALLEL`, with per-system limits), each capped at `COMPANY_MINUTES`. Companies that fail are retried, up to `MAX_TRIES` runs a day.
  - Matching and state updates happen one company at a time in the main thread (`Scan.prepare`, `read`, `finish`). `Scan.match` takes postings from any source, not only a company's site.
  - Postings pass `matches()` (title keywords, skip words, location, US-only, new within the window).
  - Pass 2 fetches descriptions for possible matches only (cached in `desc_cache.json`) and checks experience, degree and required skills (`check_requirements`).
  - Results land on New Matches: real matches first, filtered ones greyed below them. Rows left undecided too long go to Skipped.
  - The scan writes `app/debug/titles.csv` (previous run: `titles-previous.csv`), `skipped.csv` and `unread.txt` for diagnosis.
  - `add_marked` adds rows marked Add (the Add Job flow). `recheck_matches` re-filters existing rows after a settings change.
- **Link check** (`linkcheck.py`): `check_open(link)` → open / closed / unknown. `expire_closed` marks a job Expired only after two "closed" answers on different days. It checks everything weekly and the top N of the apply order daily. Answers feed jobs.csv's Link Check column. Applied jobs are never touched.
- **How long postings stay open** (`posting_days.py`): `run()` hands it every company's read. A miss from a read counts only for whole-board systems (`WHOLE_BOARD`); newest-first reads aren't reliable enough (some boards aren't in date order). For the rest, links decide: `check_recent` asks the links of recent jobs the daily scan didn't see, and `expire_closed` passes on its answers. Two misses on different days = closed. It only informs the board (`review.open_json`, `open_table`); nothing expires or reorders because of it.
- **Add Job** (`add_job.py`): paste a link, and it extracts, scores and saves one job.
- **Rescore Jobs** (`rescore.py`): recomputes Fit/Priority after Settings change.

## The automatic scan
- `Auto Scan.command` (or the board's switch, via `schedule_on/off`) writes a launchd agent, `~/Library/LaunchAgents/com.jobtracker.autoscan.plist`. It calls `auto_scan.py` at 6:30 am, then hourly to 9:30 pm.
- After one successful run a day, later calls do nothing. If Excel has the workbook open, it tries again an hour later.
- While running it holds `app/auto_scan.lock`. It records runs in `app/auto_scan.json`, logs to `app/debug/auto_scan.log`, and ends with a Mac notification.
- **Catch up** (`--catchup DAYS [--company NAME]`, started from the board) looks back N days at every active company. The board shows its progress from `auto_scan.json`.

## My Job Board
- `My Job Board.command` → `review.py`: a small `http.server` on 127.0.0.1. Its page is `app/web/board.html`, `board.js` and `board.css`.
  - GET routes: `/`, `/api/list`, `/api/cards`, `/api/posting`, `/api/settings`, `/api/scans`, `/api/status`.
  - POST routes: `/api/decide`, `/api/apply`, `/api/list-act`, `/api/add-job`, `/api/settings`, `/api/catchup`, `/api/autoscan`, `/api/open-resumes`, `/api/quit`.
- You decide on New Matches 5 at a time (Add / Skip / Interesting) and work through My list (To Apply: top picks, applied, removed).
- Every decision is written at once to `app/decisions.csv` (history) and queued in `app/review_pending.json`. The queue goes into the workbook whenever Excel doesn't have it open (Save, Done, or when the window closes).
- Interesting saves the posting text to `app/saved_postings/`. `app/autoclear.json` holds what each scan cleared, for the board's note.
- A "Resumes" link opens the Resume Builder's own page at 127.0.0.1:8790 if it's running.
- The board must be restarted after its `.py` or `web/` files change.

## Check Email
- `Check Email.command` → `check_email.py`. Gmail accounts are listed in `app/accounts.json`, with app passwords in the macOS Keychain (`setup_accounts.py`, run by Setup).
- It reads mail over IMAP, **read-only** (`readonly=True`, `BODY.PEEK`), and filters to job-related mail (ATS domains, subject hints, minus alerts).
- It classifies each email by regex rules, plus Ollama for the unclear ones (`clear_enough`). AI answers are kept in `email_ai.jsonl` as it goes (no email text), so a stopped run or a real run after a preview doesn't ask again.
- `email_match.py` picks the job: requisition ID, then conversation (`match_all`), then company plus title, then dates. It returns "several" rather than guess. `ruled_out` drops jobs first: one with another requisition ID than the email states, or posted more than 3 days after the email. `check_email.py --since DATE` (option 3 in Check Email.command) reads back to DATE once; already-read emails are skipped by `state["seen"]`. After each run `email_review.refresh` re-matches the waiting emails (subject and excerpt) and adds new guesses. Every email is read before the workbook is loaded and changed.
- Rounds (`round_label`) are dated lines in Email History: Recruiter screen, Interview, Interview 2, Final interview, Offer. Reminders are marked "(again)".
- `email_review.py` keeps the board's Emails tab (`email_review.json`): the emails it asked about and the ones it matched by itself (a 600-character excerpt each, never the whole email), your answers, and what it learned from them (conversation and recruiter, by address plus name, to job; recruiters for 120 days). One answer also fills in the other waiting emails of that conversation or recruiter. The answer 'new' adds a missing application on Save; a requisition ID the email states is saved on the job you pick (as "Job ID: X" in its description), so later emails match by it. `refresh` matches the waiting emails again after each run and each Save. `check_email.fix_titles` fills in titles of auto-added applications from their emails' subjects. `review.py` serves it (`/api/emails`, `/api/email-answer`); answers are pending decisions until Save, when `email_review.apply` updates the job, or moves a wrong match back and onto the right job.
- It holds `check_email.lock` while running and waits for `auto_scan.lock`; a scan waits for it too.
- It moves Status forward only, sets Next Action and Contact, appends to Email History, and logs to the Activity Log. Unmatched emails go to Needs Review.
- Confirmation emails for untracked jobs can add the job. A link you email yourself with "job" in the subject adds that job.
- It also flags follow-ups and marks Ghosted after the days set in Settings. Seen message IDs and the last run per account are kept in `app/state.json`.

## State files (all in `app/`, all gitignored)
The JSON files that change as you work are saved with `safe_save.write_text`: a complete new copy, then a swap, so a crash mid-save leaves the old file. Use it for any new state file.

| File | Owner | What |
|---|---|---|
| `email_review.json` | check_email / review | The Emails tab: emails it asked about or matched (subject, sender, a short excerpt), your answers, what it learned; kept 60 days after saving |
| `email_ai.jsonl` | check_email | The AI's reading of each email (no email text), kept 200 days |
| `state.json` | common / check_email / linkcheck | Check Email seen IDs and last runs, link-check answers, misc |
| `watch_state.json` | scanner/records | per-company last checked, seen postings, tries today |
| `desc_cache.json` | scanner/records | fetched posting descriptions |
| `posting_days.json` | posting_days | when each posting was first seen, last seen and gone |
| `auto_scan.json`, `auto_scan.lock` | auto_scan | run history, catch-up progress; lock while scanning |
| `decisions.csv`, `review_pending.json`, `autoclear.json` | review | board decisions, queue for the workbook, cleared-by-scan note |
| `places.json` | geo | place lookup data (built by Setup) |
| `accounts.json` | setup_accounts | Gmail addresses (passwords are in Keychain) |
| `archive.csv` | common | old Expired/Skipped jobs |
| `debug/`, `backups/`, `saved_postings/` | various | logs and diagnostics, workbook and code backups, saved posting text |

Each module loads and saves its own files today (roadmap item 12 puts them behind one storage module).

## The Resume Builder handoff
- **jobs.csv** (folder root) is written by `Tracker.export_csv()` on every save, written to a temp file and then swapped in.
  - It holds every live (not closed) job: jobs to apply to first, in apply order (**Apply Rank** 1 = do first), then applied jobs by priority.
  - Columns come from `Tracker.CSV_KEYS`: ID, Priority Score, Company, Title, Track, Role Type, Posted, Deadline, Location, Area, Location Tier, Co. Priority, Years Asked, Work Mode, Pay Min, Pay Max, Pay Unit, Status, Applied?, Date Applied, Resume Version, Next Action, Link, Requirements, Fit Score, Fit Notes, Notes, Date Added, Employment Type, Description, Apply Group, Apply Rank, Link Check.
  - **Never rename or remove these columns.** The Resume Builder reads them.
- **resume_log.csv** in `../Resume Builder/` is written only by the Resume Builder. `Tracker.import_resume_log()` reads it on save, matching by Job ID:
  - It fills Resume Version.
  - It moves a job to Applied when Submitted has a date.
  - It marks a job Expired or Skipped from the Job Expired and Dismiss dates (each acted on once).

## Diagnostic tools
Both import `watcher`, `common` (`Tracker`) and `sheets`, so the names they use must stay available on `watcher`. Both only read and change nothing in the tracker.
- **Site Check** (`Site Check.command` → `app/site_check.py [link]`): for companies the scanner can't read, it saves exactly what their careers site sends back to `app/debug/sitecheck/` with a `summary.txt`.
- **Coverage Check** (`Coverage Check.command` → `app/coverage_check.py [company…]`): for active Workday companies, it compares the keyword searches with a newest-first read of the whole board (last 14 days), lists matching jobs the searches missed, and writes `app/debug/coverage.txt` and `coverage.csv`.

## Setup and updates
- `Setup.command` creates `app/.venv`, installs `app/requirements.txt` (openpyxl, requests, beautifulsoup4, keyring), builds place data, adds Gmail accounts and optionally pulls the Ollama model.
- `Install Update.command` copies program files from a new download into the installed folder, after backing up the old ones. That's for end users; development installs use the /install-mac skill.

## Tests
`tests/` uses pytest. The `fresh_app` fixture (conftest.py) copies `app/` and the template workbook into a temp folder, so tests never touch a real tracker. `test_scenarios.py` drives My Job Board in headless Chromium (playwright). `test_site_readers.py` has a sample response per hiring system. GitHub runs them on every push (see CLAUDE.md).

`tests/tools/scan_replay.py` records one real scan's site responses in a scratch copy, then replays them on two versions of the code and compares New Matches, the Watchlist, the saved state, the logs and the requests made. Use it for changes that must not change results. Recordings hold personal data: keep them in the installed folder's `app/debug/replay/`.
