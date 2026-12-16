# Roadmap

One item per session, top to bottom. [T] = Job Tracker, [RB] = Resume Builder.
An item is done only when I've verified it works.

- [x] 0. [T] Bring in the Dec 14 Check Email edits that were made directly in my installed folder and aren't in git:
  - check_email.py: the preview mode (--preview or --dry-run saves nothing and writes app/debug/email_preview.csv), and the fix so match_job doesn't match a company on one word of a sender's personal name (for example Smith+Nephew).
  - Check Email.command: asks 1 = preview, 2 = check and update; picks preview on the first run.
  - The help text in sheets.py, and APP_VERSION = "30" in common.py.
  - README.md: add only the new "Preview first" paragraph. My folder's README is behind the repo's, so don't copy the file over. Rebuild README.html.
  - Tests: a preview changes neither the workbook nor state.json, and a sender's personal name doesn't match a company on one word.
  - Also bring in Site Check and Coverage Check, which exist only in my installed folder (app/site_check.py, app/coverage_check.py, Site Check.command, Coverage Check.command). Both import watcher and common, so the restructure items must keep them working. Add a test that each one at least starts.
  - Nothing to install, since my folder already has these. Write the new commit hash to app/installed_from.txt in my folder.
  - Verify: I run Check Email and pick the preview (once Gmail is set up; until then, just confirm it shows the 1/2 choice).

- [ ] 1. [T] Catch short-window postings. Some companies close certain postings 2–4 days after they go up. Medtronic states its closing date in the posting ("We anticipate the application window for this opening will close on - 2 Jan 2027"). The tracker already reads deadlines for To Apply jobs (perks.py) but not for New matches.
  a. Read the deadline when a job is found, and show it on New matches cards, like "Closes Dec 18 (3 days)".
  b. Short window = deadline minus posted date of 7 days or less, as a setting I can change. Give these jobs a badge and put them at the top of New matches.
  c. Show a Mac notification when a scan finds a short-window job that passes my filters.
  d. Apply Rank: a short-window job without a resume ranks right after top picks (★). My list then shows it near the top, and the Resume Builder's "next N" tailors it first. Don't change jobs.csv columns.
  e. Add a "Due soonest" order to My list and New matches: jobs with an upcoming deadline first, soonest on top, then the rest in the usual order. Highlight jobs with 3 or fewer days left.
  Jobs with no deadline behave as they do today. Most companies don't post one.
  Verify: I check the badges, order and "Due soonest" on my real board, and see a notification after the next scan that finds one.

- [ ] 2. [RB] 30 resumes per chat. Edit the Resume Builder's CLAUDE.md in its own folder (it isn't in git yet, so back it up first):
  - Each helper reports back one line (code, company, title, anything that went wrong) instead of its full report, and the chat's final reply is that list. The full report is already saved and shown on the Resume Builder page (3 weakest requirements, missing skills, Claude's questions).
  - Raise the cap from 10 to 30. If my usage limit stops a batch partway, I'll say "tailor the rest" in a new chat; everything is saved in the folder.
  - Make the same change in AGENTS.md and GEMINI.md where it applies.
  - Verify: I run a batch of 30 in the Resume Builder and review the resumes on its page.

Restructure, with no behavior change. Lay the code out so a second app (the Resume Builder) can sit beside the tracker later: tracker code, shared code (settings, storage, web server) and the board each in a clear place. Propose the layout in item 3's plan.
For each restructure item, verify that a real scan finds the same results as before, and that the board, Site Check and Coverage Check still work.

- [ ] 3. [T] Split watcher.py (about 2,700 lines; run() alone is about 360):
  - One module per job-site system (Workday, Greenhouse, Apple, Google and so on), a filters module, and run() broken into named scan steps.
  - Keep the entry points working (auto_scan.py, review.py, site_check.py, coverage_check.py, the .command files).
  - Where the tests don't cover a site's parsing, first add a test using a saved sample response (GitHub's checks can't reach live job sites).
  - After installing, run a real scan to confirm the results match.
- [ ] 4. [T] Split common.py into settings, the workbook/tracker model, and small utilities.
- [ ] 5. [T] One storage module for the state files (auto_scan.json, state.json, watch_state.json, autoclear.json, review_pending.json, decisions.csv, desc_cache.json, the title logs and so on): one place to load and save them, with atomic writes.
- [ ] 6. [T] Remove old migration code (LEGACY_LABELS, OLD_DEFAULTS, OLD_TRACKS and the like), after confirming my installed workbook and state files don't need it.

- [ ] 7. [T] Record when each posting leaves its company's feed (the last time each scan saw it). Show each company's typical days open, and use it to flag likely short windows at companies that don't post deadlines.
- [ ] 8. [T] Measure the link check against my own calls. Every expired or broken-link decision I record in the Resume Builder (job_decisions.csv) is a known answer. Report where the checker is wrong and fix what we can (for example, "still in the company's feed" for Workday companies). It stays a first guess: I still check links before tailoring.
- [ ] 9. [T] SQLite behind the storage module for descriptions, decisions, scan history and state. Excel stays the source of truth for jobs and applications.
- [ ] 10. [T] Check Email, once I've set up Gmail and tried the preview:
  - Dated round labels (recruiter screen, interview, final, offer), matching by requisition ID, and several applications at one company.
  - Compare results with and without Ollama. Keep Ollama until then.
- [ ] 11. [T] Outcome capture (most of my applications still say "Applied"), then an Insights page: response rate by role and company, time to response, and which resume versions got interviews.
- [ ] 12. [T+RB] Bring the Resume Builder into this repo as its own part of the app:
  - Code only. My bullet bank, resumes, packets, plans and logs stay out.
  - One board with tabs: New matches → My list → Resumes → Applied.
  - Its tailoring instructions become a /tailor skill.
  - Plan this one in detail with me first.
- [ ] 13. [T+RB] Apply step: try workday-autofill (github.com/HarshadLambate/workday-autofill, MIT) on 3–5 real postings, running it once per job with that job's PDF (--resume). Then either wrap it or borrow its approach into the site modules. It must never click Submit; I do that.

Parked (don't start): Settings tab #58, setup quiz #59, starter packs #60, one-click app #69, a background tailoring runner (claude -p).
