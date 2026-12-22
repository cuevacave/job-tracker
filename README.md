# Job Tracker

> Reading this on your Mac? Double-click **README.html** for an easier-to-read version.

A free job-search tracker for Mac. It keeps everything in one Excel file, reads job postings for you, ranks them, watches your favorite companies for new openings and updates application statuses from Gmail.

Job Tracker runs on your own Mac. Your jobs, emails and resume details stay on your computer. Nothing is sent to an AI company, and there is no account or subscription.

It's built for people who apply to a lot of jobs and are tired of copying titles, pay and locations into a spreadsheet by hand. You paste a job link, and it fills in the company, title, pay, location, perks, office days, posted date and deadline. It then gives the job a **Priority score (0–100)** based on location, pay, how well the job fits you and its perks.

## Table of Contents

- [What it does](#what-it-does)
- [Privacy](#privacy)
- [Requirements](#requirements)
- [Install](#install)
- [First things to set](#first-things-to-set)
- [Usage](#usage)
  - [Add Job](#add-job)
  - [Check Jobs (the job watcher)](#check-jobs-the-job-watcher)
  - [My Job Board](#my-job-board)
  - [Automatic daily scan](#automatic-daily-scan)
  - [Check Email](#check-email)
  - [Rescore Jobs](#rescore-jobs)
- [The spreadsheet](#the-spreadsheet)
- [The apply order](#the-apply-order), [Short-window postings](#short-window-postings), [How long postings stay open](#how-long-postings-stay-open), [Top picks](#top-picks) and [How Fit works](#how-fit-works)
- [Using a resume builder](#using-a-resume-builder)
- [How the Priority score works](#how-the-priority-score-works)
- [Adding a company](#adding-a-company)
- [Starter packs](#starter-packs)
- [Supported job sites](#supported-job-sites)
- [Updating](#updating)
- [Troubleshooting](#troubleshooting)
- [Uninstall](#uninstall)
- [Contributing](#contributing)
- [Credits](#credits)
- [License](#license)

## What it does

| Tool | What it's for |
|---|---|
| **Add Job** | Paste a job link and it reads the posting: company, title, pay, location, remote/hybrid/on-site, office days per week, perks (bonus, 401k match, equity, relocation, PTO…), posted date and deadline. It saves the job on **To Apply** with a Priority score. |
| **Check Jobs** | Watches the careers pages of companies you list and shows **new** postings that match your title keywords and locations. You pick which ones to add. |
| **Check Email** | Reads your Gmail (read-only) and updates each application's status: received, interview, rejection, offer. It suggests follow-ups and marks jobs as Ghosted after a set time. |
| **Rescore Jobs** | Re-rates every saved job after you change your settings (keywords, background, pay target…). |

The full text of every posting is saved in the **Postings** folder, so you still have it after the job site takes it down. That's handy for interview prep.

## Privacy

- **Everything stays on your Mac.** The tracker is an ordinary Excel file in your folder.
- **The AI is local.** The optional AI helper uses [Ollama](https://ollama.com), a free and open-source app, with the Qwen3 model. It runs on your computer, with no cloud AI and no API keys.
- **Gmail is read-only.** Check Email reads your inbox using a Google *app password*. The password is stored in your Mac's **Keychain**, not in a file. The tool never sends, deletes or changes emails.
- **Job sites see a normal visitor.** Check Jobs reads the same public job lists a visitor to the company's careers page sees, a few requests at a time.

## Requirements

- A **Mac** (Apple silicon or Intel) with a recent version of macOS
- **Microsoft Excel**, for opening the tracker
- About **3 GB of free space** for the optional AI model (about 6 GB for the larger model), plus about 200 MB for the app
- A **Gmail** account, only if you want Check Email
- An internet connection for setup and for reading job postings. The tracker file itself opens offline.

Python is installed automatically if your Mac doesn't have it (Setup will prompt you).

## Install

Setup takes about 20 minutes and is done once.

1. **Download.** On this GitHub page, click the green **Code** button, then **Download ZIP**. Unzip it.
2. **Move the folder** somewhere permanent, such as `Documents/Job Tracker`. Keep everything in that folder together.
3. **Run Setup the first time from Terminal.** macOS blocks double-clicking downloaded scripts until they've been run once.
   - Open **Terminal**: press Cmd+Space, type `Terminal`, press Enter.
   - Type `bash ` (with a space), drag **Setup.command** from your folder into the Terminal window, and press Enter.
   - After this first run, every `.command` file in the folder opens with a normal double-click.
4. **Setup walks you through three steps:**
   1. **Python libraries.** If macOS offers to install "command line developer tools", click **Install**, wait for it to finish, then run Setup again.
   2. **Gmail accounts** (optional, for Check Email). For each account:
      - Turn on [2-Step Verification](https://myaccount.google.com/signinoptions/twosv).
      - Create an [app password](https://myaccount.google.com/apppasswords) and paste it when Setup asks.
      - Make sure IMAP is on: Gmail → Settings → See all settings → Forwarding and POP/IMAP.
   3. **Free local AI** (optional, recommended). Download [Ollama](https://ollama.com/download), drag it to Applications, open it once, then run Setup again. Setup downloads the AI model (about 2.5 GB) and runs a quick speed test.

You can run Setup again any time, for example to add an email account or switch AI models. It skips anything that's already done.

## First things to set

Open **Job_Tracker.xlsx** and fill in the **yellow cells**. Most results depend on these.

**Settings tab:**

| Setting | Example |
|---|---|
| Home (city, state) and max commute | `Denver, CO`, 40 miles |
| Target and minimum total pay | 95000 / 75000 |
| Fit keywords: what you want to work on | `SolidWorks, robotics, medical devices, FEA` |
| Fit: core keywords (count double), common words (count a little), minus words, role order | Optional; see [How Fit works](#how-fit-works) |
| My background: 3–8 lines about your degree, experience, tools and what you want (and don't want) | Used by the AI to rate fit |
| My years of experience | `1`. Count internships, co-ops and grad research; most new grads have about 1. Blank counts as 0 |
| My highest degree | `Bachelor's`, `Master's` or `PhD`. Used when a posting asks "BS + 5 years or MS + 3 years" |
| Dealbreaker words in the job title | `Senior, Director` |
| Watch: title keywords, skip words and locations | For Check Jobs (see below) |

The rest of Settings (points per perk, office-day scores, weights) has sensible defaults you can change later.

**Areas tab.** It starts empty. List the metros you'd move to, from most to least preferred, each with a center city, a radius, extra points and a **Tier** (1 = best; blank = 2), e.g. `Boston metro | Boston, MA | 40 | 1 | 2`. A row with just a state code (e.g. `CO`) covers the whole state. Order matters: a job counts toward the first row it falls in, so put a city above its state (`Denver metro` above `CO`). Home is always Tier 1, remote jobs Tier 3, anywhere else in the US Tier 4.

**Watch: locations to include** starts as `Home, Area, Region, Remote, Elsewhere` (all of the US). Once your Home and Areas are set, remove `Elsewhere` to see only the places you'd consider.

**Watchlist tab.** It starts with five example companies from different fields, all paused (Active = No). Turn on the ones you want, delete the rest, and add your own: see [Adding a company](#adding-a-company) and [Starter packs](#starter-packs).

**Better AI fit scores:** in Settings, change **AI model** to `qwen3:8b` if your Mac has 16 GB of memory or more (it needs about 8.5 GB free to start, so more than 16 GB is best if you keep a lot open), then run Setup again. It's slower, but noticeably better at judging fit.

## Usage

Double-click any of these in your Job Tracker folder. If Excel has the tracker open, the tool asks you to save and close it first.

### Add Job

1. Copy a job link (from LinkedIn, a company site, Indeed and so on).
2. Double-click **Add Job**. It offers the link you just copied, so press Enter, or paste a different one.
3. Check what it found. Press **Enter** if it looks right, or type fixes, for example:
   `title=Mechanical Engineer   pay=80000-95000   location=Boston, MA   days=3   deadline=11/14`
4. The job is saved with its Priority score and a short fit note, and the posting is copied so you can paste it into your resume-tailoring tool.

**Notes:**
- **Some sites (Apple, Motional and others) build pages with code the tool can't read.** If the details look wrong, open the posting in your browser, select all and copy (Cmd+A, Cmd+C), then type `c` at the review prompt.
- **Pasting a link for a job you already have** offers `r` to re-read it, `a` to mark it applied, or `t` to make it a top pick.
- **Top pick:** after adding, Add Job asks "Top pick?". A top pick goes to the top of your list; see [Top picks](#top-picks).
- **No Terminal needed:** My Job Board's **+ Add a job** box does the same (link, or the pasted page for LinkedIn and Handshake).
- **When you apply,** set the job's **Status** to `Applied` (or **Applied?** to `Yes`) and it moves to the Applied tab on the next run. If you use a resume builder that writes `resume_log.csv`, it's done for you: see [Using a resume builder](#using-a-resume-builder).

### Check Jobs (the job watcher)

Each row on the **Watchlist** tab is one company: its name and the link to its careers page or job board. Double-click **Check Jobs**:

- **s** = scan for new jobs (quick, no AI)
- **a** = add the jobs you marked **Add** on the **New Matches** tab: no questions, a few seconds each, saved every 5 jobs
- **b** = both

A scan lists postings that are **new**, have one of your **title keywords** (engineer, engineers and engineering count as the same word, so "manufacturing engineer" matches L3Harris' "Associate, Manufacturing Engineering"), contain none of your **skip words** or **senior-level words**, and are in a **location** you'd consider. Type the numbers of the ones you want to add, or review them later on the New Matches tab: set **Action = Add** to add one, or **Dismiss** to hide it.

**Requirement check.** After the scan, Check Jobs reads the full description of each possible match (only those, several companies at once) and fills in the **Pay**, **Requirements** and **Filtered** columns on New Matches:

- **Experience:** a posting whose *required* experience is **your years + 2 or more** is filtered (with 2 years: 4 or more; type your own number in **Watch: filter postings that require at least (years)** to change it). Preferred lines and "Preferred" sections don't count, ranges use the low end (`3-5 years` = 3), and if the posting offers a shorter path for your degree (`BS + 5 or MS + 3`) that one is used. A degree you hold that is a path of its own ("Bachelor's degree **or** 5+ years", "5 years **or** a MS degree") asks no years; neither do "up to 4 years", "entry-level through about 4 years" and "no experience required with a Bachelor's". Spelled-out numbers count ("Three to 5 years" = 3). Lines about how long employees have stayed ("an average of 10+ years with the company") are ignored.
- **Degree field:** a posting whose degree line names **only** fields that aren't yours (by default CS, computer engineering, software, IT) is filtered. If it also accepts engineering, a field of yours, "a related field", or ends an open list with "etc.", it's kept and labeled, e.g. `CS-leaning`.
- **Required skills:** phrases in **Watch: required-skill dealbreakers** (empty at first) filter a posting when they appear in a required line.
- **Local candidates only:** a posting that only hires people who already live nearby ("only considering candidates local to position location", "must live within commuting distance") is greyed, unless the job is in your Home area. The wording is on Settings: **Watch: local-candidates-only wording**. Postings that only say they won't pay for a move are not greyed; My Job Board tags them **no relocation help**. Postings that mention a security clearance are tagged **security clearance** (on New matches and My list; hover the tag to read the sentence, since it can mean required, preferred, or "must be able to get one"). Both wordings are on Settings (**Review: no-relocation wording**, **Review: security-clearance wording**) and on My Job Board's Settings tab.
- **Pay:** a posting that lists pay is filtered when the top of its range is below your **Minimum acceptable total pay** (hourly pay counts as × 2080). Postings without pay are never filtered for pay. Switch: **Watch: filter jobs whose top pay is below my minimum**.
- **Filtered jobs** are shown **greyed** below the real matches (My Job Board: the **Filtered out** tab), with the reason and the posting's own words, once each. When you trust the filter, set **Watch: show filtered jobs on New Matches** to `No`: they're left off and listed in `app/debug/skipped.csv` instead.
- **Can't read a posting?** It's kept, marked `not checked`. Descriptions are remembered for 30 days, so re-scans are fast.
- **Add Job** runs the same check and prints a heads-up; it never blocks you.

All the lists are on Settings under **JOB WATCHER** (filter years, degree fields that count for you, fields that aren't, preferred-line words). Set the years to `0` to turn the experience filter off.

**Watchlist columns:**

| Column | What it does |
|---|---|
| Careers link | The company's job board. See [Supported job sites](#supported-job-sites) |
| Extra title keywords | Added to your main keyword list for this company. Start with `only:` to use **only** these, e.g. `only: structural, civil, facade` |
| Active | `No` pauses the company |
| Priority | 1–6. Check Jobs asks which priority to scan (Enter = 1). Put huge or slow companies at 2 or 3 and scan them on other days |
| Max Tier | 1–4: the farthest location tier you'd take **at this company** (see the Areas tab). Big companies with offices everywhere work well at `2`: jobs in other places are found but greyed. Blank = no limit |
| My notes | Your own notes, e.g. "HQ Philadelphia, big in Boston" |
| Where they post (auto) | Filled in each scan, e.g. "Boston metro 7 · Elsewhere 16" |
| Last checked / Last result | When it was scanned and what happened ("290 postings scanned, 3 new matches") |

**How far back it looks:**
- **A company's first scan:** for a small company (60 postings or fewer), every matching job that's still open; for a big company, the last **60 days** (**Watch: first scan looks back (days)**), so jobs posted before you added it aren't missed.
- **Catch up** (My Job Board > Settings): looks back 60 days at every company, or one, with your current settings. Use it after changing title keywords, skip words or places (scans only check new postings, so older ones aren't re-checked otherwise) or after a long break. Jobs you've been shown, skipped or saved aren't repeated.
- **Later scans:** the days since that company's last scan, plus 2, between 3 and 14. After a longer break, the board shows a note offering **Catch up**.
- **No repeats:** a job is never listed twice, and never if it's already in your tracker. The same title at the same company in a **different place** is a different job, so it is listed (Lockheed's "Mechanical Engineer - E2" in King of Prussia even though you have the Littleton one).
- **A company that fails for a moment** (timeout, dropped connection) is tried once more at the end of the same scan. If it still fails, nothing is lost: its next scan looks back to its last successful one.
- **Warnings:** Check Jobs warns you when a priority group hasn't been scanned in 10 days.
- **Settings:** all of these numbers are under **JOB WATCHER**.

**Recheck (r).** Re-runs your current settings (title words, experience, degree, skills, pay) on the New Matches rows you haven't added or dismissed. Rows that now fail are greyed with the reason; rows that now pass are un-greyed. Use it after changing skip words or filter settings. Nothing is added, dismissed or removed.

**Deep scan (d).** Scans one company you name (even a paused one) for every open matching job, however old, instead of only recent ones. Use it after adding a big company, or to catch up on one. Jobs you've already been shown aren't repeated.

**Am I missing jobs?** Every scan writes `app/debug/titles.csv`: every posting it read and why it was or wasn't shown (`MATCH`, `no title keyword`, `skip word: CPU`, `senior: Senior`, `location: …`, `older than this scan's 14 days`, `filtered: …`). Open it in Excel and sort by **Result**. Titles marked `no title keyword` that you'd want tell you which keywords to add; a skip word that catches good jobs tells you which to remove. Each scan also keeps the one before as `titles-previous.csv`, so you can compare two scans. Workday, Apple and Google list every job posted in your scan window; other keyword-search sites (Eightfold and others) only list jobs that matched your keyword searches. If a site cuts a scan short ("asked to slow down"), Check Jobs lists that company at the end under **Partly checked**: run it again later.

**Adding the jobs you marked (a).** Each posting is read, scored and saved on To Apply without any questions (no AI, so it's quick; Rescore Jobs can use the AI later). If a posting doesn't list pay, the pay the scan read from the job list is used. At the end you get a summary: jobs added, jobs it couldn't read (usually taken down; they stay marked Add), and jobs without pay (also saved in `app/debug/no_pay.txt`).

**New Matches columns:**

| Column | What it means |
|---|---|
| Track | `Engineering` or `Other engineering / adjacent` (from **Track:** words on Settings) |
| Role Type | Rotational / Early Career, Project / Product Mgmt, Applications & Field, Quality & Reliability, Test & Validation, Manufacturing & Process, Controls & Robotics, Integration, Systems, Design / R&D, or Other (from the **Role type:** rows on Settings, checked top to bottom) |
| Tier | 1 = Home, an Areas row = its Tier, 3 = Region and remote, 4 = elsewhere in the US |
| Years | Years of experience the posting requires for your degree. Blank = not stated. Filter it, e.g. 0–2 plus blanks |
| Co. Priority | The company's Watchlist priority |
| Same Job, Other Links | The same job posted more than once (same title, place and description): the copies are folded into one row and their links listed here |

**Order:** jobs to decide (and ones marked Add) first, then greyed ones, then ones you've added or dismissed; within each group, newest posting first.

**Keeping the list fresh.** Once a week after a scan (or any time with **x**), Check Jobs checks whether your saved jobs and undecided New Matches are still posted. It counts pages that stay up but say the job is gone ("this job no longer exists", "applications are closed"), and it asks sites built with code (Apple, Google, Eightfold, Oracle) whether the posting still exists. A job is marked **Expired** only after it looks closed on two different days; Applied jobs are never touched. On the other days, every scan (including the automatic one) checks just the **top 15 jobs of your apply order**, so the jobs you're about to apply to are never more than a day old (Settings > **Link check: top jobs checked daily**; 0 = weekly only). A passed **deadline** never closes a job (many stay open until filled): it adds a reminder in **Next Action** instead. Expired and Skipped jobs untouched for 60 days move out of the workbook into `app/archive.csv`.

**The same job twice.** When you add a job, it's compared with what you already have: the same page (a Workday link with `/en-US/` or `?q=engineer...` from a search is the same page as the job's own link), the same company and **requisition ID** (R78708 in `..._R78708-1`, or one stated in the posting), or the same company, title and location with word-for-word the same description. A match isn't added again; if the copy you had came through a search link, it gets the job's own link. Two different requisition IDs are always two jobs, even with the same text.

**After the priority question,** it asks **"Just some areas this time?"**. Press Enter for all your locations, or type part of an area name to see only matches there (`boston`, `LA`). For several areas, separate them with commas: `NYC metro, New Jersey`.

**Tips:**
- **How big companies are searched:** on **Workday** sites, Check Jobs reads the company's whole board newest-first back to your scan window, so every recent matching title is found. Once a week it also runs all your keyword searches over the full 14 days, to catch the rare job a board lists out of date order (the other days skip them, which makes daily scans much faster). Some boards are really two newest-first lists one after the other, so once a month each Workday board is read to the end; a board that starts over partway down is then read to the end on every scan, until a monthly check finds it in date order again. **Apple and Google** are read the same way (newest first, then the weekly keyword searches). Other keyword-search sites (Eightfold, SuccessFactors, Phenom…) are searched with all your title keywords; Eightfold sites are read more slowly because they limit fast readers.
- **Big companies** (thousands of postings) work best with a few specific keywords: `only: mechanical, design engineer`.
- **Exact phrases:** quotes require the words together, in order. `"product engineer"` won't match "Product Deployment Engineer".
- **Grow your skip words** from what you dismiss, e.g. `software, sales, HVAC`. Phrases work too and are safer than single words: `electrical engineer, electrical design` skips those titles but keeps "Electrical/Mechanical Engineer" and "Electro-Mechanical Engineer".
- **Senior filter:** **Watch: senior-level title words** and **Watch: level words** are plain lists you can edit. At consulting firms, add `Associate` if it's a senior title there.
- **Titles that contain a skip word:** a skip or senior word doesn't count when it's part of a title keyword you listed. With the keyword `associate product manager`, "Associate Product Manager" gets through even though `Manager` is a skip word; "Senior Associate Product Manager" is still skipped.

### My Job Board

Double-click **My Job Board** (first time: in Terminal, type `bash `, drag **My Job Board.command** in, press Enter). A page opens in your browser; it's served from your Mac only, nothing goes online. Keep the Terminal window open while you use it.

The tabs: **New matches** (jobs the scans found, to decide on) · **My list** (the jobs you're applying to) · **Interesting** · **Skipped** · **Filtered out** · **Settings**.

- **New matches** shows your undecided New Matches, 5 at a time. **It opens on everything, newest found first**, so the jobs from the latest scan are on top with a green **New** tag. For your preferences press **My order** (the [apply order](#the-apply-order)) and **Tier 1-2**; **Clear filters** brings everything back. Each job shows its company and group, title, years asked, Fit, pay, posted date, locations and tiers, requirements, the fit notes, and the full saved description (click **Description** or press **E**). The link is there too.
- **Watch-out words** (Settings) are highlighted on the job and in its description, e.g. security clearance, travel or PE license (change them to subjects you want to read closely, like thermal or CFD). They never hide a job.
- **The same job in several places** is one card listing each location; tick the ones you want and press Add (the others count as skipped).
- **Order:** **Newest found**, **My order**, **Fewest years** (fewest years asked first, "not stated" after them, then newest) or **Due soonest** (an upcoming deadline first, soonest on top). [Short-window](#short-window-postings) jobs stay on top in every order. It changes only the order; your filters stay. Next to it, **Tier 1-2** shows only Tier 1, 2 and unclear places, and **Clear filters** shows everything again.
- **Filters** (press **F** to fold them away): Tier, Years asked, Posted (this week, last 2 weeks, older), Role Type, **Track** (Engineering, or Other engineering / adjacent: program, customer-facing, sales and supply roles) and a search box; under **More filters**: Found (latest scan, this week, older), company Priority, Group (Referral/Top/Other) and Pay listed. Tap a chip to show only those; tap again to undo; no chip in a row = all of them. Each chip shows how many jobs you'd see. The board opens on everything, newest found first, each time. When a Tier filter leaves 5 or fewer jobs, a note offers to include the other tiers. (Tier 3-4 only has jobs from companies without a lower **Max Tier** on the Watchlist: the scan doesn't keep jobs outside a company's Max Tier. Raise it to see them from the next scan, or deep scan the company for older ones.)
- **Add (A)** puts the job on My list (the same as Check Jobs > a). **★ Top pick (T)** adds it as a [top pick](#top-picks), at the top of My list. **Skip (S)** dismisses it; press a number for a reason (yours are on Settings > **Review: skip reasons**), **O** to type your own, or Enter for none. **Later (L)** moves it to the end for now.
- **Interesting (I)** is for jobs that aren't a fit now but are worth keeping an eye on or a side project (a cool company, a stretch role...). Pick a reason the same way (Settings > **Review: interesting reasons**). The job leaves New Matches and goes on the **Interesting** tab of the workbook, and the full posting text is saved in `app/saved_postings` (the tab links to it), so you still have it after the posting is taken down.
- When you've decided on all 5, the next 5 load. **Next 5 (N)** passes over the ones you haven't decided and shows the 5 after them; at the end of the list the board goes back to the top, to the jobs you passed. Your decisions are recorded as you go and written to the workbook (and the jobs you added put on My list) when you press **Save to workbook** or **Done: save and close**, or close the Terminal window. If the tracker is open in Excel, close it first; anything not saved yet is saved the next time you open the screen.
- **My list** is the **To Apply** tab of the workbook, in the [apply order](#the-apply-order): short-window jobs first, then top picks, then by Fit. Each job shows its company, title, Fit, pay, place and tier, posted date, deadline, years asked, the latest link check, your notes and the description. The buttons:
  - **★ Top pick** moves it to the top (**Not a top pick** undoes it).
  - **Applied** moves it to **Applied** (switch at the top: **To apply / Applied**). On Applied, **Not applied** moves a job back if you pressed it by mistake. If you use a resume builder that writes `resume_log.csv`, jobs you submit there move to Applied by themselves.
  - **Not interested** (status Skipped) or **Job closed / expired** (status Expired) takes it off My list; both go to the Closed tab of the workbook.
  - **Open posting ↗** opens the job's page in a new tab (every card on New matches, Interesting and Skipped has one too; key **O**).
  - **Copy posting** copies the whole posting (title, company, place, pay, link and the text), ready to paste into ChatGPT, Claude or your notes to tailor your resume.
  - **Sort:** **Apply order** (the default: the [apply order](#the-apply-order), the same as jobs.csv's Apply Rank, which the Resume Builder goes by), **Referrals first**, **Last added**, **Fewest years** or **Due soonest**. The **Group** filter shows just Referral, Top or Other companies; **Track** shows Engineering or Other engineering / adjacent.
  - **Labels:** **Resume built** = a resume was made for it in the Resume Builder but it isn't marked Submitted there. **Same title as #150 (applied)** = a different posting with the same title at that company, one you applied to.
  - **5 at a time** or **Show all** (a compact table); filters by Tier, Group and Role, and a search box. After each change, **Undo** appears at the top until you change something else.
  - Like everything on the board, these changes are written to the workbook when you press **Save** or **Done**.
- **+ Add a job** (top right) adds a job from anywhere: LinkedIn, Handshake, a friend's link, a company not on your Watchlist. Paste the link and press **Add**; it goes on My list. Sites that need you signed in (LinkedIn, Handshake) can't be read from the link alone: open the posting, press Cmd+A then Cmd+C, and paste the whole page into **Posting text** (menus and all are fine). **Job title** and **Company** are optional; type them if the board asks or to correct what it read. Tick **Top pick** to put it at the top. A job you already have isn't added twice (same link, requisition ID or posting); ticking Top pick still makes it one. The job is added straight to the workbook (close it in Excel first; not while a scan is running).
- **Resume Builder ↗** (top right; only when there's a **Resume Builder** folder next to Job Tracker) opens the Resume Builder's page. If it isn't running, the board starts it for you, the same as double-clicking **Resume Builder.command** in the Resume Builder folder next to Job Tracker; its page opens in its own tab a few seconds later.
- **Jobs you don't decide on don't pile up.** At the end of each scan, a job that has sat on New matches undecided moves to **Skipped** with the reason **No decision after N days**: Tier 4 (far away) jobs after **5 days**, everything else after **20**. Days count from the day the job was found (not posted); jobs at your **referral companies** and jobs in an unclear place (Tier ?) always get the longer limit; a job that's also listed somewhere new keeps its card. A job you've decided on but not saved yet is left alone. The scan summary says how many moved, and the board shows a note the next time you open it (**See them** opens the list). **Bring back** puts one back on New matches with a fresh clock. Change the days on the board's **Settings** tab (or Settings > **Review: clear far jobs after (days)** / **Review: clear other jobs after (days)**); 0 = never. Scans have always taken undecided jobs off New matches 30 days after they were found; those go to Skipped now too. The first time this runs, jobs already on the board start counting from that day.
- **Filtered out** shows the jobs the scan set aside, with the reason (too many years asked, a skip word, outside a company's Max Tier...; the filters work there too); **Skipped** and **Interesting** show what you skipped or saved, with a **Bring back** button. On **Skipped**, **Show** picks **All**, **Skipped by me** or **Cleared (no decision)**, and the search box finds a company, title, place or reason. **Settings** edits your company groups, watch-out words, reasons and the clearing days.
- **Every decision is kept** in `app/decisions.csv` (date, decision, reason and the job's details), so you can look back at what you add versus skip. The posting text of each job you decide on is kept too, in `app/decision_texts.jsonl.gz` (job sites take postings down, and the scan's own copy is forgotten after 30 days). The Skipped tab says how many are kept.

### Automatic daily scan

Let your Mac scan for you every morning: on My Job Board, open **Settings** and press **Turn on** under **Automatic daily scan**. The first time it runs, macOS may ask whether Python can open your folder: click **Allow**. The same section has **Catch up**, which checks the last 60 days in the background (you get a notification when it's done).

**Auto Scan.command** does the same from Terminal, with a few extras (first time: in Terminal, type `bash `, drag **Auto Scan.command** in, press Enter):

- **1 = turn on.** Every active Watchlist company is scanned once a day from 6:30 am. If Excel has the tracker open, or there's no internet yet, it tries again every hour until 9:30 pm. If the Mac was asleep at 6:30, it runs when the Mac wakes. It runs when the lid is open (plugged in, or on battery with 30% or more), or with the lid closed only if the screen is on and you've used the Mac in the last 10 minutes (an external monitor and keyboard); otherwise with the lid closed it waits, even plugged in, because macOS sleeps through the scan then (one lid-closed morning took 6 hours, 4 of them asleep). **Leave the lid open overnight** (the screen can still turn off). While it scans it keeps the Mac awake (macOS's caffeinate). Every skipped try is logged with what the Mac reported (power, lid, last used), and if the Mac still went to sleep during a scan the log says so. **A scan never leaves half the companies unread:** any company it couldn't read (a site down, or the Mac asleep) is tried again at the next :30, up to 3 times that day, and only those companies; the day counts as done once every company has been read. Four companies are read at the same time (each site still one request at a time; Eightfold companies take turns, since Eightfold slows down fast readers), so a full scan takes a fraction of the time. One company can take at most 10 minutes (a healthy one takes under 6), even if a single request hangs; past that, what was read is kept and the rest is read next scan. A notification tells you what it found ("7 new matches, 3 in Tier 1-2"); the jobs are on New Matches as usual.
- **3 = run now.** Start a scan in the background, e.g. to test it. If macOS asks whether Python may access your Desktop or Documents folder, click **Allow** (otherwise the scheduled scan can't open your tracker; see Troubleshooting).
- **4 = show the log** of the last scan (also in `app/debug/auto_scan.log`).
- **5 = wake the Mac at 6:25 am** (asks for your Mac password; needs the lid open). Leave it plugged in overnight if you can: check the battery icon says it's charging (`pmset -g ps` in Terminal should say 'AC Power'). Undo with `sudo pmset repeat cancel`.
- **2 = turn off.** Removes the schedule completely.

The automatic scan only finds and greys jobs. Adding them (a), recheck (r) and deep scans (d) stay in Check Jobs.

### Check Email

Double-click **Check Email**. It reads recent emails from the accounts you added in Setup and:
- **Matches each email to a job** in your tracker, by requisition ID, conversation, job title and application date (or adds the job if it's a confirmation for one you didn't track). It never picks a job whose requisition ID differs from the one the email names, or a posting that went up after the email arrived. If several jobs at a company fit, it asks you on **Needs Review** instead of guessing.
- **Updates the Status:** Applied, Screening, Assessment, Interview, Offer, Rejected, Withdrawn. Interview rounds are dated in the job's Email History, and reminders don't count as new rounds.
- **Suggests follow-ups** after 10 days without a reply, and marks **Ghosted** after 30 (both changeable in Settings).
- **Logs every change** on the **Activity Log** tab, and puts emails it isn't sure about on **Needs Review**.
- **Asks you on My Job Board.** The **Emails** tab (with a red count when something is waiting) shows each email it couldn't place: the date, sender, subject, its first few lines and an **Open in Gmail** link. Under it are the jobs it thinks fit, each with what tells it apart from jobs of the same name (location, requisition ID, pay, status, the date you applied, a link to the posting), marked if the email names its city or requisition ID, and a list of all your applications. Pick one, or **Not about a job I track**; **Save** updates that job and marks the Needs Review row done. Your answer also settles the other waiting emails in that conversation or from that recruiter (you can undo any of them), and it's remembered: later emails from them go to that job by themselves. A recruiter is told apart by address and name, since a company's scheduling mailbox can write for several recruiters. If you did apply but the job isn't on your tracker, choose **It's an application that's missing here**: the company, job title and requisition ID are filled in from the email, you can add the date you applied, and **Save** adds it with the right status. Each email also shows the title and requisition ID it names, with a link that searches the company's job site (or the web) for it. Postings that were taken down won't show up there.
- **Lets you check what it did by itself.** The same tab lists the emails it matched on its own in the last 30 days, each subject next to the job it picked and why. If one went to the wrong job, press **Wrong job?** and pick the right one: Save moves the update there and puts the wrong job back as it was. The tab also says how often the right job was among its guesses, and how many of its own matches you've corrected.

**Preview first:** when you open Check Email it asks **1 = preview** or **2 = check and update**. A preview goes through your email the same way but saves nothing. It lists every status change, new job, Needs Review item, follow-up and Ghosted mark that a real run would make, and the full list is saved to `app/debug/email_preview.csv`, with the reason each job was picked. The first time, it picks the preview for you.

**Applications from before the tracker:** the first run reads back 60 days. If you applied to jobs earlier, choose **3 = look further back, once** and type a start date (like 2026-08-01). It offers a preview first, then reads the older mail it hasn't read yet. Confirmation emails add those applications to your tracker, with the date and requisition ID, and later emails about them follow. Emails still waiting on the **Emails** tab get the added jobs as new guesses. After that, Check Email goes back to reading only new mail.

**Easy on your Mac:** the AI reads only the emails the simple rules can't. It doesn't start unless there's enough free memory, and it stops if your Mac runs low; the rules then finish the job. If you close the window partway, the next run reuses the AI's answers so far. Check Email and the job scan wait for each other.

**Phone tip:** email yourself a job link with "job" in the subject. The next Check Email adds it, or marks it applied if the subject also says "applied".

### Rescore Jobs

After changing your keywords, background, pay target or AI model, double-click **Rescore Jobs**. It re-rates every job on To Apply (or every job, if you choose) and shows each change. Jobs whose saved posting looks incomplete are listed so you can re-read them (Add Job → paste the link → `r`).

## The spreadsheet

| Tab | What's on it |
|---|---|
| **To Apply** | Jobs you haven't applied to, best Priority first. Jobs closing within 3 days get a boost. |
| **New Matches** | New postings from Check Jobs, waiting for you to Add or Dismiss. Greyed rows were filtered (reason in the Filtered column). |
| **Applied** | Applications in progress; anything needing action is at the top. |
| **Closed** | Rejected, Ghosted, Withdrawn, Skipped, Declined and Expired (posting taken down). |
| **Interesting** | Jobs you marked Interesting on My Job Board: not a fit now, worth a side project. Links to the saved posting text; a My notes column is yours. |
| **Needs Review / Activity Log** | From Check Email (see above). |
| **Watchlist** | Companies for Check Jobs. |
| **Settings / Areas** | Your preferences (see [First things to set](#first-things-to-set)). |

**Notes:**
- **Jobs move between tabs on their own.** Change a job's **Status** or **Applied?** cell and it moves on the next run.
- **Columns with a lighter header are formulas** (Priority, Days Since Posted, Days Left, Est. Total Comp, Perks), so don't type in them. Fix a detail cell instead, e.g. set 401k Match to 4%, and they update instantly.
- **The [+] above the far-right columns** opens the scoring details: each perk, the four scores, the sentence each perk came from, and the full description.
- **Backups:** the last 10 versions of the tracker, plus the last version of each of the past 14 days (so a run of saves can't push out yesterday's copy), and the last 10 versions of the program files are kept in `app/backups`; older ones are deleted.
- **Company names** are tidied when a job is added: `1000 KLA Corporation` → `KLA`, and a job on a company's own job board gets your Watchlist name for it.

## The apply order

One order decides what to apply to first, everywhere: My list, the To Apply tab, New Matches' **My order** view, the daily link check of your top jobs, and jobs.csv's **Apply Rank** (what the Resume Builder goes by).

1. **Short-window jobs** without a resume yet, soonest deadline first (see [Short-window postings](#short-window-postings)).
2. Then **[top picks](#top-picks)**.
3. Then **Fit**, in whole points: every 9.x before every 8.x.
4. Within the same point, the **freshest** first.
5. Then the exact Fit.

- **Freshest** combines the posted date and the deadline: a job never counts as older than the days it has left before its deadline, minus one. Posted 4 days ago with 1 day left counts as posted today, so it comes before a job posted yesterday; posted a month ago with a week left counts as 6 days old. A passed deadline is ignored (many stay open; the daily link check catches closed ones).
- **Location, company group and years asked aren't part of the order.** Use the filters for them (Tier, Group, Years), or make the jobs you care most about top picks. On My list, **Referrals first** puts jobs at your referral companies on top (each part still in the apply order).
- **Groups** (Settings, or My Job Board's Settings tab): **Apply: referral companies** and **Apply: top companies**, comma-separated; every other company is Other. They set each job's Group (the Group filter, and Apply Group in jobs.csv). Names match like Co. Priority does, so a job filed under a company's legal name still counts.
- **Fit** is the same 0-10 score on New Matches and To Apply (see [How Fit works](#how-fit-works)); the AI can refine it on To Apply with Rescore Jobs.

### Short-window postings

Some companies close a posting a few days after it goes up, and say so in the posting ("the application window for this opening will close on 2 Jan 2027"). Each scan reads that deadline (or the closing date the job site itself lists) for every job it finds. New Matches has a **Deadline** column, red when 3 or fewer days are left, and each job on My Job Board shows **Closes Dec 18 (3 days)**.

- A job is **short-window** when its deadline is **Watch: short window (days)** (default 7) or fewer days after it was posted. If the posting has no date, the day it was found counts. 0 turns this off.
- Short-window jobs get a red **Short window** badge and sit at the top of New matches, whatever the order.
- When a scan (the daily scan or Catch up) finds one that passes your filters, you get a Mac notification naming it.
- On My list, a short-window job without a resume comes first in the apply order, before top picks, soonest deadline on top. That's jobs.csv's Apply Rank too, so the Resume Builder tailors it first. Once it has a resume, or its deadline passes, it goes back to its usual place.
- **Due soonest** (an order on New matches and My list) puts every job with an upcoming deadline first, soonest on top, then the rest in the usual order.
- Most companies don't post a deadline. For those, see [How long postings stay open](#how-long-postings-stay-open).

### How long postings stay open

Most companies don't post a deadline, so the tracker also learns how long each company's postings usually last. Every scan notes which postings are up and which are gone, and My Job Board shows it:

- Jobs show a line like **Usually open about 24 days** once there's enough data about the company (at least 10 postings watched and 3 closed).
- An amber **Often closes fast** badge marks a job with no deadline, posted within the last **Watch: short window (days)**, at a company where at least 1 in 4 postings closed that quickly. Hover it for the numbers. It's only a hint: it doesn't change the order, Apply Rank or jobs.csv, and it never sends a notification. 0 turns it off.
- **Settings > How long postings stay open** lists every company, fastest first. **Rough** means part of it comes from older weekly link checks, which can be a week or more off.
- A posting counts as closed only when it's gone on two different days. Where a site gives its whole job list (Greenhouse, Lever and similar), the scan can tell. Big job boards are read only a few days back each day, so there the job's own link decides: once a day, the links of your recent jobs that the scan didn't see are checked (up to 300, about 3 minutes). Eightfold and Google job pages stay up after a job closes, so those companies take longer to learn.
- The record is `app/posting_days.json`. It stays on your Mac, and it never expires or removes a job.

### Top picks

Make the jobs you most want to apply to **top picks** and they go first (after [short-window](#short-window-postings) jobs): at the top of My list (the To Apply tab), and Apply Rank 1, 2, ... in jobs.csv (what a resume builder sorts by). There's no extra column: a top pick has a **★** at the start of its **Notes**, and its **Fit** shows **10** with the note "★ Top pick (fit set to 10)". Top picks are ordered among themselves by the usual rules.

- **Make one:** ★ Top pick (T) on a new match or on My list, the Top pick box under + Add a job, "Top pick?" in Add Job (or `t` for a job you already have), or in Excel type `*` at the start of the job's Notes (it becomes ★ on the next run).
- **Undo:** Not a top pick on My list, or delete the ★ from Notes. On the next run the real Fit comes back.

### How Fit works

Fit (0-10) comes from the words in the posting (benefits and legal text ignored), your role order, and the years the job asks. Every card on My Job Board says why it got its score, e.g. `Keywords 8.5 · Role Design / R&D +1 | Matched: injection molding (title), DFM, ... | Minus: RF`.

- **Fit: core keywords** count double, **Fit keywords** count once, and **Fit: common words** (design, test, analysis...) count about a third, so a posting can't score high just by saying "design" and "test". A word in the title counts 1.5x; a word mentioned twice or more in the posting counts fully, once counts half.
- **Fit: minus words** lower the score: -3 in the title, -1.5 mentioned twice or more, -0.5 for one passing mention. They never hide a job.
- **Fit keywords: project/program roles** (schedule, milestones, stakeholders, cross-functional, phase-gate...) also count for jobs whose Role Type is Project / Product Mgmt (project, program and product managers, project engineers, program planners), because those postings talk about schedules and people more than tools. For these jobs one passing mention of a minus word doesn't count.
- **Senior words in a title keyword you asked for** don't count, the same as in the scan: with `associate program manager` in your title keywords, Associate Program Manager isn't treated as senior, and its Fit goes by the years the posting asks. Senior Program Manager still is.
- **Fit: role order** lists Role Types from best to worst, groups separated by `>`, e.g. `Design / R&D > Manufacturing & Process, Quality & Reliability, Test & Validation, Integration > Systems, Applications & Field`. The first group gets +1, the last -2; types you don't list count as the middle. Blank = off.
- **Fit: target titles** are titles you'd apply to on the title alone (Mechanical Engineer, Manufacturing Engineer, Quality Engineer...). Plain entry-level postings are written in plain words (design, test, CAD), so on keywords alone they'd sink under niche roles. A job whose title, without its level and anything after a dash, comma or bracket, is exactly one of them gets a Fit of at least 6 before the experience check: `Mechanical Engineer II - Satellite Hardware` and `Associate Mechanical Engineer` count, `Data Center Mechanical Engineer` and `Image Quality Engineer` don't. One passing mention of a minus word doesn't count against it, and an entry-level word in the title (**Fit: entry-level title words**: I, 1, Entry Level, Early Career, Associate...) adds 1.
- **Experience:** a job asking far more years than you have is scaled down (a posting with the right words but 8+ years asked still scores low).
- **Check it against your own decisions:** `app/decisions.csv` records what you added and skipped on My Job Board; the jobs you add should mostly score higher than the ones you skip. If a kind of job you like keeps scoring low, add its words to core keywords.

## Using a resume builder

The tracker and a separate resume tool can work together through two plain files, without ever editing the same file:

- **`jobs.csv`** (next to the workbook, rewritten on every run): every live job with its ID, company, title, Track, Role Type, location, tier, pay, status, link, the full description, its place in [the apply order](#the-apply-order) (**Apply Group**: Referral / Top / Other, and **Apply Rank**: 1 = apply first, blank once applied), a **Requirements** summary such as `Years: 3+; Degree: BS Mechanical/Aerospace (or related); Skills: GD&T, Creo; Citizenship: US`, and **Link Check**, the latest check of whether the posting is still up: `Open (11/24)`, `Looked closed once (11/24)`, `Couldn't tell (11/24)` (with `; looked closed 11/20` if it did earlier), or blank if never checked. Anything with the word *closed* deserves a look before you tailor a resume. Read it by column name.
- **`resume_log.csv`** in a folder named **Resume Builder** next to your Job Tracker folder, written only by the resume tool. Columns: `Job ID, Resume Version, Base, File, Created, Submitted, Accomplishments`, and optionally `Expired`, `Dismissed` and `Dismiss Reason`. A row may have no Resume Version (a job closed or dismissed before a resume was made). On each run the tracker fills **Resume Version** on the matching job, and moves the job to **Applied** only when **Submitted** has a date (a resume being made is not an application). An **Expired** date (the posting closed before you applied) marks a job you haven't applied to **Expired**; a **Dismissed** date (you decided not to apply) marks it **Skipped**, with the Dismiss Reason in its note. Either way it gets a note and an Activity Log line. Each date is acted on once: if you reopen the job in the tracker it stays open, and clearing the date in the resume tool changes nothing here. Jobs you've applied to, or that are already closed, are never touched. If a Job ID appears more than once, the newest row wins. The tracker never writes this file, and skips it if it isn't there.

## How the Priority score works

Priority (0–100) is a weighted average of four scores out of 10 each. The weights are on the Settings tab.

| Score | Based on |
|---|---|
| **Location** | Home (within your commute) scores highest, then your Areas in order, then your preferred states (Region), then elsewhere. Remote and hybrid scores depend on office days per week. |
| **Pay** | Estimated total comp (base + bonus + 401k match + sign-on spread over 2 years) compared with your minimum and target. Missing pay gets a neutral score. |
| **Fit** | Your fit word lists and role order (see [How Fit works](#how-fit-works)) and the experience level the job asks for; with the AI on, Rescore Jobs also has it compare the job's duties with your background. |
| **Perks** | Points per perk found in the posting (equity, strong health, PTO, gym, WFH stipend…). |

Every perk the AI reports is checked against the posting's own words, and the sentence it came from is saved, so you can always see why.

## Adding a company

Most companies take under a minute to add:

1. Go to the company's careers page and copy its address, e.g. `https://careers.example.com`.
2. Paste it into a new **Watchlist** row (Company in column A, link in column B) and run **Check Jobs**.
3. Look at the row's **Last result**:
   - **"X postings scanned"**: it works.
   - **"Not supported"**: open any one of the company's jobs, click **Apply**, and copy the address of the page that opens. That's usually the company's real job board. Paste it into the row instead and run Check Jobs again.

**Links that work** usually contain one of these:

| In the link | Hiring system |
|---|---|
| `myworkdayjobs.com` or `myworkdaysite.com` | Workday |
| `greenhouse.io` | Greenhouse |
| `lever.co` | Lever |
| `ashbyhq.com` | Ashby |
| `smartrecruiters.com` | SmartRecruiters |
| `eightfold.ai`, or `/careers?pid=` on a company site | Eightfold |
| `icims.com` | iCIMS |
| `oraclecloud.com` or `/sites/CX_` | Oracle |
| `bamboohr.com`, `ats.rippling.com`, `breezy.hr`, `recruiting.paylocity.com` | BambooHR, Rippling, Breezy, Paylocity |

Company-branded sites built on SuccessFactors or Phenom are recognized from the page itself, so paste the careers page.

**Shorten the link:** for Workday, keep only the part up to the site name, e.g. `https://jj.wd5.myworkdayjobs.com/JJ`. For Greenhouse, Lever and Ashby, keep only the company's board, e.g. `https://job-boards.greenhouse.io/spacex`. A link to a single job works too.

**Still not supported?** Some companies use systems the watcher can't read (Taleo, Paycom, JazzHR, Dover, or fully custom sites like Amazon and IBM). Use the company's own job alert emails, and [request the site](#contributing) on GitHub.

## Starter packs

Ready-to-paste companies and keywords by field. Copy the rows you want into your **Watchlist** (Company in column A, link in column B), and use the suggested keywords in **Settings → Watch: title keywords** or as `only:` keywords on those rows. The same list is in **companies.csv** in this folder. Links were checked in October 2026; companies sometimes move their job boards, so if one stops working, use [Adding a company](#adding-a-company) to find the new link.


### Civil & structural

Suggested keywords: `structural, structures, civil, building, enclosure, facade, façade, forensic, geotechnical, bridge, transportation`

| Company | Careers link |
|---|---|
| Thornton Tomasetti | https://careers.thorntontomasetti.com/us/en/search-results |
| WSP | https://emit.fa.ca3.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_2001/jobs |
| Arup | https://jobs.arup.com/jobs/search/22120486 |
| Stantec | https://hdhl.fa.us6.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/jobs |
| AECOM | https://careers.smartrecruiters.com/AECOM2 |


### Mechanical, robotics & automation

Suggested keywords: `mechanical, mechatronics, robotics, electromechanical, design engineer, test engineer, controls engineer`

| Company | Careers link |
|---|---|
| Boston Dynamics | https://bostondynamics.wd1.myworkdayjobs.com/Boston_Dynamics |
| Agility Robotics | https://boards.greenhouse.io/agilityrobotics |
| Figure AI | https://job-boards.greenhouse.io/figureai |
| Skild AI | https://job-boards.greenhouse.io/skildai-careers |
| Intuitive | https://careers.smartrecruiters.com/Intuitive |
| Symbotic | https://symbotic.wd504.myworkdayjobs.com/Symbotic |
| Machina Labs | https://jobs.lever.co/MachinaLabs |


### Medical devices

Suggested keywords: `mechanical, R&D engineer, design engineer, product development engineer, test engineer, design quality`

| Company | Careers link |
|---|---|
| Medtronic | https://medtronic.wd1.myworkdayjobs.com/MedtronicCareers |
| Johnson & Johnson | https://jj.wd5.myworkdayjobs.com/JJ |
| Boston Scientific | https://bostonscientific.eightfold.ai/careers?domain=bostonscientific.com |
| Stryker | https://stryker.wd1.myworkdayjobs.com/StrykerCareers |
| Edwards Lifesciences | https://edwards.wd5.myworkdayjobs.com/EdwardsCareers |
| Insulet | https://insulet.wd5.myworkdayjobs.com/insuletcareers |
| Dexcom | https://dexcom.wd1.myworkdayjobs.com/Dexcom |
| ZOLL | https://zoll.wd5.myworkdayjobs.com/ZOLLMedicalCorp |


### Aerospace, space & defense

Suggested keywords: `mechanical, structures, propulsion, test engineer, integration engineer, design engineer`

| Company | Careers link |
|---|---|
| SpaceX | https://job-boards.greenhouse.io/spacex |
| Blue Origin | https://blueorigin.wd5.myworkdayjobs.com/BlueOrigin |
| Rocket Lab | https://job-boards.greenhouse.io/rocketlab |
| Sierra Space | https://sierraspace.wd1.myworkdayjobs.com/Sierra_Space_External_Career_Site |
| Anduril | https://job-boards.greenhouse.io/andurilindustries |
| Boeing | https://boeing.wd1.myworkdayjobs.com/EXTERNAL_CAREERS |
| NASA JPL | https://citjpl.wd5.myworkdayjobs.com/Jobs |


### Semiconductors & hardware

Suggested keywords: `mechanical, process engineer, equipment engineer, test engineer, hardware engineer, product engineer`

| Company | Careers link |
|---|---|
| KLA | https://kla.wd1.myworkdayjobs.com/Search |
| Microchip | https://wd5.myworkdaysite.com/en-US/recruiting/microchiphr/External |
| Apple | https://jobs.apple.com/en-us/search |
| Google | https://www.google.com/about/careers/applications/jobs/results/ |


### Analysis, test & data (hardware-adjacent)

Suggested keywords: `test engineer, validation engineer, reliability engineer, data analyst, systems engineer, analysis engineer`

| Company | Careers link |
|---|---|
| Draper | https://draper.wd5.myworkdayjobs.com/Draper_Careers |
| Philips | https://philips.wd3.myworkdayjobs.com/jobs-and-careers |
| Illumina | https://illumina.wd1.myworkdayjobs.com/illumina-careers |
| Stanley Black & Decker | https://sbdinc.wd1.myworkdayjobs.com/Stanley_Black_Decker_Career_Site |

## Supported job sites

**Add Job** reads most job links, including Greenhouse, Lever, Workday, Ashby, SmartRecruiters, Eightfold, LinkedIn and pages with standard job data. For anything else, use the copy-the-page method (`c`).

**Check Jobs** reads these hiring systems:
- Workday
- Greenhouse
- Lever
- Ashby
- SmartRecruiters
- Eightfold
- SuccessFactors
- Phenom
- iCIMS
- Oracle Recruiting
- Paylocity
- BambooHR
- Rippling
- Breezy HR
- Apple's and Google's careers sites
- Arup's job site (jobs.arup.com). Search there (for example, location: United States), and put the results link (`https://jobs.arup.com/jobs/search/<number>`) on the Watchlist. If Arup later shows "0 postings read", the saved search has expired, so search again and paste the new link.

Paste a company's careers page and it works out the system itself. If the Last result says **Not supported**, open one of that company's jobs, click **Apply**, and use the link of the page that opens. That's often the company's real job board. Companies on Taleo, Paycom, JazzHR or fully custom sites (e.g. Amazon, IBM) aren't supported; use their own job alerts.

## Updating

Updates never touch your tracker, Gmail logins, saved postings or AI model, and the old program files are backed up to `app/backups` first.

1. Close Excel.
2. Download the new version and unzip it.
3. Open **Terminal** (Applications > Utilities), type `bash ` (with a space), drag **Install Update.command** from the new folder into the Terminal window, and press Enter. (Double-clicking it usually fails with "Apple could not verify it is free of malware".) When it asks, drag your existing Job Tracker folder into the window.

The version number is shown at the top of Check Jobs, Add Job, Check Email and Rescore Jobs.

## Troubleshooting

| Problem | Fix |
|---|---|
| "cannot be opened because it is from an unidentified developer" | Right-click the file → **Open** → **Open**. Or run Setup once from Terminal (see [Install](#install)). |
| The tracker file disappeared from Finder | In Terminal: `chflags nohidden ~/Documents/"Job Tracker"/Job_Tracker.xlsx` (adjust the path to your folder). |
| "The tracker is open in Excel" | Save and close it (Cmd+S, then Cmd+W), then press Enter. |
| AI is off: "not enough free memory" | Close some apps or browser windows, or switch Settings → AI model to `qwen3:4b` and run Setup. Everything still works without AI. |
| AI is off, or "took over 75 seconds" | Open the Ollama app once, run Setup again, or switch Settings → AI model to `qwen3:4b` (faster). Everything still works without AI, just less accurately. |
| Add Job saved the wrong title or company | Type fixes at the review prompt (`title=…`, `company=…`), or copy the posting page and type `c`. |
| Check Jobs: "sent a web page instead of job data" | The site was down or busy (e.g. a Workday outage). Try again in a few hours. |
| Check Jobs: "0 postings read… send the file app/debug/…" | The site's page format wasn't recognized. Open an issue on GitHub and attach that file. |
| Check Jobs finds very few jobs | Press Enter at "Just some areas this time?", check your title keywords and skip words. After changing them, press **Catch up** on My Job Board > Settings: scans only check new postings. |
| Check Email can't log in | Use an **app password** (not your normal password), and make sure IMAP is on in Gmail settings. |
| Automatic scan: "can't open your Job Tracker folder" | macOS blocked the background scan from your Desktop/Documents folder. System Settings → Privacy & Security → **Files and Folders** (or **Full Disk Access**) → allow **python3**, then Auto Scan → 3 to test. Or keep the Job Tracker folder somewhere outside Desktop/Documents/Downloads. |
| Automatic scan didn't run | Auto Scan → 4 shows the log. The Mac must be on (or asleep and able to wake), the tracker closed in Excel, and the internet connected. |

## Uninstall

If you turned on the automatic scan, open Auto Scan and choose **2** first. Then delete the Job Tracker folder. If you installed Ollama and don't need it for anything else, drag it from Applications to the Trash and delete the `.ollama` folder in your home folder (press Cmd+Shift+. in Finder to show hidden folders). Gmail app passwords can be removed at [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords).

## Contributing

Questions, bugs and ideas are welcome. Please use **Issues** on this GitHub page. When reporting a problem, include:
- the message you saw (a screenshot of the Terminal window is fine),
- the version number shown at the top of the tool,
- for Check Jobs problems, the company's careers link and any file the message asked you to send.

**Request a job site:** if a company still says "Not supported" after trying its Apply-page link, open an Issue using the **Request a job site** template and fill in the company, its careers link and the Apply-page link.

**Suggest companies:** good companies and links for the [starter packs](#starter-packs) are welcome. Open an Issue, or edit **companies.csv**.

Please don't post your tracker file, emails or app passwords in an issue.

### Running the tests

The `tests` folder checks the tracker without touching anyone's real data: every test works on a fresh copy of the app and the empty starter workbook, with fake job sites.

- `tests/test_reqcheck.py`: the requirement readers (years of experience asked, degree fields) on real posting wording. When a posting is misread, add its wording here with the right answer.
- `tests/test_scenarios.py`: end-to-end runs of `tests/scenarios/`: a fresh install, scans (first look, Catch up, clearing undecided jobs), the automatic scan, and My Job Board in a headless browser (Next 5, filters, Settings > Scans, the card buttons).

```
pip install -r app/requirements.txt -r requirements-dev.txt
python -m playwright install chromium
python -m pytest tests
```

GitHub runs them on every push (macOS with Python 3.9 and 3.12, and Linux): see the **Actions** tab.

## Credits

Built with help from Claude, Anthropic's AI assistant. Job Tracker itself never sends anything to Claude or any other AI company.

## License

[MIT](LICENSE) © Job Tracker contributors
