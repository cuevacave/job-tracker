# Roadmap

Top to bottom, one item or a small batch per session. [T] = Job Tracker, [RB] = Resume Builder.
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

- [x] 1. [T] Catch short-window postings. Some companies close certain postings 2–4 days after they go up. Medtronic states its closing date in the posting ("We anticipate the application window for this opening will close on - 2 Jan 2027"). The tracker already reads deadlines for To Apply jobs (perks.py) but not for New matches.
  a. Read the deadline when a job is found, and show it on New matches cards, like "Closes Dec 18 (3 days)".
  b. Short window = deadline minus posted date of 7 days or less, as a setting I can change. Give these jobs a badge and put them at the top of New matches.
  c. Show a Mac notification when a scan finds a short-window job that passes my filters.
  d. Apply Rank: a short-window job without a resume ranks right after top picks (★). My list then shows it near the top, and the Resume Builder's "next N" tailors it first. Don't change jobs.csv columns.
  e. Add a "Due soonest" order to My list and New matches: jobs with an upcoming deadline first, soonest on top, then the rest in the usual order. Highlight jobs with 3 or fewer days left.
  Jobs with no deadline behave as they do today. Most companies don't post one.
  Verify: I check the badges, order and "Due soonest" on my real board, and see a notification after the next scan that finds one.

- [x] 2. [T] Fit: titles with "Manager" are scored as senior. "Manager" is on Watch: senior-level title words, so Fit gives "Associate Program Manager" and "Technical Program Manager I" Level 1 and roughly halves the score (all 9 manager titles on My list today). The scan already ignores a senior word that's part of a title keyword I asked for; Fit doesn't. Use the same rule in Fit.
  - Also look at why program, project and product roles score 0-3 even though I add most of them (31 of 41): few mechanical keywords, and minus words like "cloud". Propose a fix in the plan; don't just raise numbers.
  - Report how Fit compares with my Add/Skip decisions before and after. Today an added job outscores a skipped one 62% of the time (56% without top picks, whose Fit is forced to 10).
  - Verify: Associate/Technical Program Manager postings no longer show Level 1, and their Fit looks right to me on my board.

- [x] 3. [T] Keep the posting text for every job I decide on. Skipped and filtered jobs keep their description only 30 days (desc_cache.json), and decisions.csv has no description, so the text a ranker would learn from (item 15) disappears.
  - Save the text with each Add, Top pick, Skip and Interesting decision, keyed like decisions.csv (compressed is fine). Backfill whatever the cache still has.
  - Personal data: gitignored, never committed.
  - Verify: the count of saved texts matches my decisions, and a job I skipped over 30 days ago still has its text.

- [x] 4. [RB] 30 resumes per chat. Edit the Resume Builder's CLAUDE.md in its own folder (it isn't in git yet, so back it up first):
  - Each helper reports back one line (code, company, title, anything that went wrong) instead of its full report, and the chat's final reply is that list. The full report is already saved and shown on the Resume Builder page (3 weakest requirements, missing skills, Claude's questions).
  - Raise the cap from 10 to 30. If my usage limit stops a batch partway, I'll say "tailor the rest" in a new chat; everything is saved in the folder.
  - Make the same change in AGENTS.md and GEMINI.md where it applies.
  - Verify: I run a batch of 30 in the Resume Builder and review the resumes on its page.

- [x] 5. [RB] A quality-and-token check for tailoring, so I can find the cheapest model that doesn't cut quality, and measure each code change.
  - A fixed test set of about 5 past jobs across role types whose resumes I approved (their packets are saved). Runs in a scratch copy of the Resume Builder folder, so my real resumes, logs and bank are never touched.
  - I start it from a chat (for example "benchmark Sonnet medium") or a .command. Per job it records tokens used, time, whether the check passed first try, MUST FIX rounds and page units. Plan how to read token usage.
  - Quality: compare each new plan with the resume I approved (wording IDs, skills, posting requirements covered), plus a blind side-by-side page where I pick the better resume without knowing which run made it.
  - Save every run to a results file, so a model, an effort level or a code change can be compared with the baseline.
  - Rough starting point: my weekly usage went from 11% to 16% over the item 4 batch of 28 resumes (Dec 18), about 0.18 points each.
  - Verify: I run it on today's setup and one other model, and read the comparison.

- [x] 7. [T] Record when each posting leaves its company's feed (the last time each scan saw it). Show each company's typical days open, and use it to flag likely short windows at companies that don't post deadlines.

- [x] 7b. [T] Newest-first reads that stop too early (found while building item 7). Some Workday boards are two newest-first lists back to back (KLA, Blue Origin, BD: 3 of 31), so the read stopped in the first list's "30+ days" tail and missed most of their new jobs. Apple pages read as fewer than 15 jobs, which was taken as the last page. Both counted as complete, so daily scans also skipped the keyword searches.
  - Read each Workday board to the end once a month, and every scan for a board that starts over; don't judge Apple's last page by its size.
  - Verify: KLA, Blue Origin and Apple show recent matches on my board that they didn't before.

- [ ] 8. [T] Check Email, once I've set up Gmail and tried the preview:
  - Dated round labels (recruiter screen, interview, final, offer), matching by requisition ID, and several applications at one company.
  - Compare results with and without Ollama. Keep Ollama until then.

Restructure, with no behavior change. Lay the code out so a second app (the Resume Builder) can sit beside the tracker later as an optional part (item 14): tracker code, shared code (settings, storage, web server) and the board each in a clear place. Propose the layout in item 10's plan.
For each restructure item, verify that a real scan finds the same results as before, and that the board, Site Check and Coverage Check still work.

- [ ] 10. [T] Split watcher.py (about 2,700 lines; run() alone is about 360):
  - One module per job-site system (Workday, Greenhouse, Apple, Google and so on), a filters module, and run() broken into named scan steps.
  - Keep the entry points working (auto_scan.py, review.py, site_check.py, coverage_check.py, the .command files).
  - Where the tests don't cover a site's parsing, first add a test using a saved sample response (GitHub's checks can't reach live job sites).
  - After installing, run a real scan to confirm the results match.
  - Before changing code, record one real scan's site responses (kept in app/debug in my folder, never committed), so a replay can compare the old and new code's New Matches output in minutes. Use the same check for items 11, 13 and 12.

- [ ] 11. [T] Split common.py into settings, the workbook/tracker model, and small utilities.
  - Done as one batch with item 13: both are small and change common.py.

- [ ] 13. [T] Remove old migration code (LEGACY_LABELS, OLD_DEFAULTS, OLD_TRACKS and the like), after confirming my installed workbook and state files don't need it.

- [ ] 12. [T] One storage module for the state files (auto_scan.json, state.json, watch_state.json, autoclear.json, review_pending.json, decisions.csv, desc_cache.json, the title logs and so on): one place to load and save them, with atomic writes.

- [ ] 15. [T] Personal job ranker, first version: learns from my own decisions, and is measured before it's shown.
  - Embed each posting (title plus the duties and qualifications text) with a small local embedding model through Ollama (for example nomic-embed-text), and store the vectors.
  - Train a simple model (logistic regression) on Add and Top pick vs Skip, using item 3's saved text. Leave out automatic clears ("No decision after N days") and closed or broken-link skips: they aren't about the job.
  - Test it on my newest decisions after training on older ones. It must beat today's Fit (62%, or 56% without top picks; after item 2's fix, whatever Fit scores then) or it isn't shown.
  - Show it as its own score next to Fit, with a "My taste" order on New matches and My list. Don't change Apply Rank or jobs.csv columns yet.
  - Verify: I read the test report and try the new order on my real board.

- [ ] 16. [T] The ranker keeps learning as I decide.
  - Refit after each scan (seconds at this size), counting recent decisions more, since what I want is shifting.
  - Keep a new version only if it beats the current one on my latest decisions. Log each version and its score.
  - It never hides jobs: New matches still opens on Newest found, so I keep seeing jobs it scores low and it can learn when it's wrong.
  - After item 9, outcomes (screen, interview, offer) count as stronger signals than Add.
  - Verify: after a week of decisions, the log shows refits and whether each beat the version before.

- [ ] 9. [T] Outcome capture (most of my applications still say "Applied"; Check Email fills this in), then an Insights page:
  - Response rate and time to response by role type, company group, tier, and days from posted to applied. resume_log.csv already records group, fit, tier and years asked when I applied.
  - Show the count with every rate. Below about 20 responses in a group, say it's too few to judge.
  - Which resume versions got interviews. Comparing single bullets waits until there are hundreds of responses, since company, role and timing matter far more than one bullet.
  - Outcomes become labels for the ranker (item 16).

- [x] 6. [RB] Fewer tokens per resume. Moved up on Dec 18, after item 5's first benchmark. A resume takes in about 58k new tokens: about 29k is the packet, and about 26k is the helper's startup (instructions and tool descriptions).
  - Give the Resume Builder folder a private git history first, on my Mac only and never uploaded, since it isn't in this repo until item 14.
  - Lighter packets: about 80% of a packet is the approved-wordings list (171 wordings, many near-copies), and the facts notes alone are about a quarter. Send only what this job can use (for example wordings for its role type, shorter facts), without hiding a wording the job needs.
  - Slimmer helper startup: give the helper only the tools it needs. Find out whether this also works in my usual tailoring chats.
  - Stay on Sonnet high, which beat medium 4 to 0 in my blind picks, with 1 about the same. Trying Opus high since Dec 20: it was about even with my applied resumes (3 to 2), which beat Sonnet high 5 to 0. Judged directly on the same packets, Opus beat Sonnet high 4 to 0, with 1 about the same, so it stays on Opus high.
  - Measure with item 5: tokens per resume drop and quality doesn't.
  - Verify: I judge Sonnet high before and after blind on the Compare Resumes page, and review a few new resumes.
  - Moved down on Dec 20 so the tracker's Gmail, restructure and fit predictor items come first. It's almost finished: wrap it up in its own Resume Builder session when convenient. It touches no tracker code, so it blocks nothing.

- [ ] 14. [T+RB] Bring the Resume Builder into this repo as its own part of the app:
  - Optional: someone who downloads the Job Tracker from GitHub can use it with or without the Resume Builder. Without it, nothing about the Resume Builder shows or is needed (no Resumes tab, no extra setup or libraries); turning it on later is one simple step. One repo and shared code, so nothing is written twice.
  - Code only. My bullet bank, resumes, packets, plans and logs stay out.
  - One board with tabs: New matches → My list → Resumes → Applied.
  - Its tailoring instructions become a /tailor skill.
  - Plan this one in detail with me first.

- [ ] 17. [T] Measure the link check against my own calls. Every expired or broken-link decision I record in the Resume Builder (job_decisions.csv) is a known answer. Report where the checker is wrong and fix what we can (for example, "still in the company's feed" for Workday companies). It stays a first guess: I still check links before tailoring.
  - Start with Eightfold and Google: as of Dec 18 the checker had never found a closed job there (143 and 41 links), so it probably can't tell. Item 7's record skips their links for that reason.
  - Known closings: use only the Expired calls from tailoring chats (job_decisions.csv: 33 by Dec 18), where I'd just opened the link. Dismissed and Set aside say nothing either way, and the board's Expired button doesn't count: I sometimes used it to mean "not applying". Compare each with what the checker said before I looked.
  - Feed those Expired calls into item 7's record as confirmed closings. They show that a job had closed by that day, not when it closed.

- [ ] 18. [T] Audit deadline reading, so short windows aren't missed (follows item 1). Today 37 of about 1,700 saved postings give a deadline we can read.
  - For a sample of postings from every job-site system (Workday, Greenhouse, Eightfold, Apple, Google and so on), compare the deadline we read with the posting and with the site's own closing-date field, where its feed or job page has one.
  - Report what's missed (other wordings, relative windows like "7 days from posting", dates only in the site's data), fix what we can, and add each wording we find as a test.
  - Verify: I read the report, and a missed deadline from it now shows on my board.

- [ ] 19. [T] SQLite behind the storage module for descriptions, decisions, scan history and state. Excel stays the source of truth for jobs and applications.

- [ ] 20. [T+RB] Apply step: try workday-autofill (github.com/HarshadLambate/workday-autofill, MIT) on 3–5 real postings, running it once per job with that job's PDF (--resume). Then either wrap it or borrow its approach into the site modules. It must never click Submit; I do that.

Parked (don't start): Settings tab #58, setup quiz #59, starter packs #60, one-click app #69, a background tailoring runner (claude -p).

Parked Dec 18: interview prep and story bank inside the Resume Builder. I prep in my own interview project, which already has a template and a stories doc. It may only need to read a job's posting, tailored resume and weakest requirements from the Resume Builder folder, which takes instructions and no code. Revisit after trying that on a real interview.
