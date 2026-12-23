# Changelog

What changed, why, and what it measurably did. Newest first, one entry per roadmap item.
Each entry gives the problem, the decision and its reason, the result, and the commits.
Changes before Dec 15, 2026 are in the git history.

## Dec 23, 2026: A crash can't damage saved decisions or scan history (item 10b)
- **Problem:** six data files were overwritten in place, and a half-written file is read as empty. A crash or a full disk mid-save could lose board decisions that weren't in Excel yet, or make the scan forget what it had seen.
- **Decision:** write a complete new copy, make sure it's on the disk, then swap it in. One shared function does this for the five files on the roadmap, for the saved job descriptions (the largest file, so the longest save), and for the three places that already had their own version of it. Files that are already damaged are still read as empty; reading them more carefully belongs to item 12.
- **Result:** the tests cut a save short for real: the system stops the write at 1,000 bytes, or kills the process there. The old code damaged all six files both ways; the new code kept all of them. A recorded scan replayed with the old and new code gave identical results, weekly (32,931 postings) and daily (16,164). No such crash has been seen in real use, so this is prevention.
- **Commits:** (filled in when ticked)

## Dec 22, 2026: The scanner split into parts, with the same results (item 10)
- **Problem:** one 2,803-line file held 23 job-site readers, the filters, the New Matches list and a 390-line scan function. Most readers had no test, so a small change could break a site without anyone noticing.
- **Decision:** one module per hiring system, separate modules for filters, descriptions and the New Matches list, and the scan as named steps. Every reader returns its jobs in the same shape, so job-alert emails can plug in later as one more source. To show nothing changed, I recorded one real scan's site responses first, then ran the old and new code on the same recording. Two live scans can't show that, because the sites change in between.
- **Result:** on 32,931 postings from 81 companies, the old and new code gave identical New Matches, Watchlist results, saved state, logs and site requests, in all six kinds of scan I replayed (weekly, daily, Catch up, resumed, one company, one area). The comparison was tested too: it missed the first rule I broke on purpose, because nothing in the partial recording was near that limit. After I covered that rule, it caught 5 of 6 deliberate breaks; the sixth, a search-term limit, has no effect with my settings. The largest file is now 515 lines, and each of the 23 readers has a sample test.
- **Live check:** two live scans one after the other found 89 and 88 jobs. The gap came from the sites: at five Workday companies "posted X days ago" moved up a day between the scans, and a new posting appeared. Scanning the 13 companies that differed with both versions at the same moment gave the same New Matches. The next morning's real scan found 47 new matches.
- **Commits:** ea8588c, c6631ca

## Dec 21, 2026: Check Email that picks the right job and doesn't overload the Mac (item 8)
- **Problem:** the first preview froze my 16 GB Mac: the local AI model needs about 6 GB and about 3 GB was free. A second preview, without the AI, showed that matching took the first job that fit. About 9 in 10 of my applications are at companies where I applied more than once. Of 59 status changes it wanted to make, 9 were on jobs I applied to after the email arrived, and 9 on jobs never marked Applied.
- **Decision:** the AI loads only if it fits with memory to spare, stops when the Mac runs short, and reads only emails the rules can't. Matching uses the requisition ID, then the conversation, then the title, and rules out jobs applied to later. When several jobs fit, it asks me instead of guessing, since a wrong "Rejected" is worse than a question. Check Email and the scan take turns, because both save the workbook.
- **Result:** on the same two months of mail, changes on jobs applied to later went from 9 to 0. The 4 left on jobs not marked Applied are 2 applications the tracker had missed, confirmed by email. 95 of 282 job emails matched by requisition ID; 23 go to Needs Review, up from 10. The rules also caught a rejection the old ones missed. A preview without the AI takes about 2 minutes. The guard correctly refused to load the model on my Mac with 5.5 GB free; it hasn't been tried partway through a real AI run yet, and rules against rules plus AI isn't compared yet.
- **Then:** checking the result in the Excel tabs was hard: I couldn't see which job an email was matched to, and settling a Needs Review item meant looking up my applications by hand. Two interview emails I expected weren't updated: they named no job and I had several applications at each company, so they went to Needs Review.
- **Decision:** a new Emails tab on My Job Board asks which job, with its guesses and all my applications to pick from, and lists what it matched by itself so I can spot and fix a wrong one. My answers are remembered by conversation and by recruiter address (not by shared senders like Workday, which write for every job), so the same question isn't asked twice. It keeps a short excerpt of each email, not the whole text, so I can tell what it's about without opening Gmail.
- **Then:** on my real board I got stuck on two jobs with the same name at the same company, applied the same day, and I had to answer two emails from the same recruiter separately. Each choice now shows location, requisition ID, pay and a posting link, and is marked when the email names its city or ID. One answer settles the recruiter's or conversation's other waiting emails. A recruiter is told apart by address and name, because one company's scheduling mailbox wrote for its recruiters.
- **Then:** 12 emails were left that were about applications from before the tracker's 60 days, and the board suggested same-title postings I never applied to (another requisition, posted later). Rather than adding each by hand, Check Email can now look further back once: the old confirmation emails add those applications by themselves, and the waiting emails get them as guesses. Two rules keep a confirmation off the wrong posting: a different requisition ID, or a posting date after the email, rules a job out.
- **Then:** the look-back added 12 applications without a title, 7 of them at one company, so its guesses were bare ID numbers. The titles were in the confirmation subjects, in a wording the code only read for companies already on the tracker. Other waiting emails were about applications the tracker never had, so no guess could be right. Career sites help little here: of 3 old requisition IDs I looked up, 1 was still posted.
- **Decision:** titles come from the emails' own subjects, and each run fills in the missing ones. Waiting emails are matched again after every run and every Save, and guesses that can't be right are dropped. A missing application can be added from the email itself, already filled in. A requisition ID in an email is saved on the job I pick, so the next email about it matches by itself. Applications nothing tells apart are pointed out, since any of them is fine.
- **Result:** on a copy of my tracker, all 7 got their titles, and 3 of the 14 waiting emails narrowed to one guess. 6 more are about missing applications and can now be added.
- **Commits:** 38c4202, cd1c167, a48132b, 9ec1503, 5d15e00

## Dec 20, 2026: Newest-first reads that stopped too early (item 7b)
- **Problem:** 3 of 31 Workday boards (KLA, Blue Origin, BD) are two newest-first lists back to back, so the read stopped in the first list's "30+ days" tail. Apple sends 20 rows a page, but a job listed for several teams counts once, so a page read as 13 jobs, which was taken as the last page. Both reads counted as complete, so daily scans skipped the keyword searches too, and new jobs there could wait up to a week.
- **Decision:** read each Workday board to the end once a month. A board that starts over partway down is read to the end on every scan, until a monthly check finds it in date order. This costs fewer requests than running all the keyword searches every day, and it sees every job, not just the top keyword matches. Boards over 2,000 postings in date order are read to that limit once, then normally. Apple's last page is no longer judged by its size.
- **Result:** in a daily scan on a scratch copy, recent postings read (last 3 days) went from 14 to 59 at KLA, 11 to 81 at Blue Origin, 39 to 43 at BD and 13 to 112 at Apple. Title-matching ones went from 9 to 75 at those four. The other 28 boards read the same jobs as before. The first scan after the update found 22 new matches that earlier scans had missed. A daily scan of the 32 Workday, Apple and Google companies went from 71 s to 146 s. The first scan after the update took about 10 minutes, measured before a fix that cut Abbott and Hitachi Rail from about 5 minutes each to 2.
- **Commits:** 4f39ebf

## Dec 20, 2026: Fewer tokens per resume, and tailoring on Opus (item 6)
- **Problem:** a resume took in about 65k new tokens, mostly the job's packet and the helper's startup. Separately, the latest batch and the Sonnet benchmark runs were tailored much less than the resumes I had applied with.
- **Decision:** packets show short facts, leave out wordings the rules say to avoid, and show only the best wordings of the AI projects unless the posting mentions AI; one command shows the rest. A slim helper starts with only the tools it needs, which works in the Code tab but isn't offered in Cowork, so tailoring moves to the Code tab. Tailoring uses Opus at high effort, set in the helper itself. Before, helpers used whatever model the chat happened to be on. A skills or coursework line that would wrap now stops the build, so a resume can't come out longer than one page.
- **Result:** on the benchmark's 5 jobs, new tokens per resume fell from about 65k to 38k, and 5 resumes used 2% of a weekly limit. The packet text fell by about a fifth. Replaying 219 past plans, every wording they used is still in the new packets or one command away. Opus changed 39 of every 100 bullets from the starting plan, close to the 41 of the resumes I applied with; Sonnet changed 15, or 23 with the lighter packets and full reports back. In blind picks Opus did at least as well as the resumes I applied with: 3 to 2 the first time, and 3 to 0 with 2 about the same when I judged them again with reasons (I had seen them before by then). Sonnet lost all 5. Judged directly on the same lighter packets, Opus beat Sonnet 4 to 0, with 1 about the same. Opus costs about twice as much per resume by list price ($0.34 against $0.16). With the same packets, Sonnet and Opus take in about the same number of new tokens, so the saving comes from the packets and the helper, not the model. Five jobs is a small sample.
- **Commits:** `9b1dcf8`, `b524164`, `5fca076`, `22b993f` (changelog and roadmap only; the Resume Builder isn't in this repo yet)

## Dec 18, 2026: How long each company's postings stay open (item 7)
- **Problem:** most companies don't post a deadline, so a job that closes within days looks like any other.
- **Decision:** record when each posting disappears, and show each company's typical days open plus an "Often closes fast" badge. Postings still open count too, since averaging only the closed ones makes every company look fast. The badge only informs; it doesn't change the order.
- **Result:** testing against real sites changed the design. Of 39 jobs missing from 14 days of Workday lists, 25 were still open, so only sites that give their whole list can close a job by themselves; elsewhere the job's own link decides. A scan of 8 companies found the same jobs before and after. The daily link check took about 3 minutes for 295 links. Only a few companies have enough data on day one, and the badge hasn't been tested on real closings yet.
- **Commits:** `ca58776`

## Dec 18, 2026: A benchmark for resume tailoring (item 5)
- **Problem:** there was no way to tell whether a cheaper model, or a lighter prompt, makes worse resumes. The only number was a rough share of a weekly usage limit.
- **Decision:** re-tailor 5 past jobs in a scratch copy with frozen data, and read exact token counts from Claude Code's logs. I judge quality blind: two resumes side by side, with the runs hidden until every job is judged. Similarity to the resume I applied with is recorded but isn't the score, since different isn't always worse.
- **Result:** in the first comparison I preferred Sonnet at high effort over medium 4 to 0, with 1 about the same. Medium cost only about 15% less. The automatic scores (keywords, overlap) nearly tied, so the blind picks mattered. It also showed that a packet is about 29k tokens, not the estimated 18k. Five jobs and one run each is a small sample.
- **Commits:** `e39a982`, `b229b2d` (changelog and roadmap only; the Resume Builder isn't in this repo yet)

## Dec 18, 2026: 30 tailored resumes per chat, up from 10 (item 4)
- **Problem:** every helper agent sent its full report back to the main chat, which filled up after about 10 resumes.
- **Decision:** helpers send one line each, since the full report is already saved and shown on the review page. Only instructions changed, no code. A batch that stops partway can be resumed in a new chat.
- **Result:** one chat tailored 28 resumes, for about 5 points of a weekly usage limit. Measuring the input showed that 80% of each job's 18k-token packet is one list, so that's the next thing to trim.
- **Commits:** `ec95d50` (roadmap only; the Resume Builder isn't in this repo yet)

## Dec 18, 2026: Posting text kept for every decision (item 3)
- **Problem:** descriptions were deleted after 30 days, so a future job ranker would have had nothing to learn from.
- **Decision:** one append-only compressed file instead of a bigger cache, so each click only adds a line. A job can be stored twice, which is fine for training.
- **Result:** recovered the text of 854 of 888 past decisions, in 1.4 MB. The other 34 were never read in the first place.
- **Commits:** `0312902`

## Dec 18, 2026: Fair Fit scores for program, project and product roles (item 2)
- **Problem:** Fit treated "Manager" as senior, which roughly halved entry-level program manager scores. Its keywords were all mechanical skills, so these roles scored 0-3.
- **Decision:** use the scan's existing rule for senior words, and give project roles their own keyword list. Adding them to the target titles would only have set a minimum score and hidden the problem.
- **Result:** average Fit for the project and product jobs I added rose from 1.3 to 4.1. Overall agreement with my add/skip decisions barely moved (67.2% to 67.6%), which is why a ranker that learns from those decisions is on the roadmap.
- **Commits:** `6e24006`

## Dec 17, 2026: Jobs that close within days are caught (item 1)
- **Problem:** some companies close a posting 2-4 days after it goes up, and deadlines were only read for jobs already on the list.
- **Decision:** read the deadline during every scan. Jobs open 7 days or fewer get a badge, a Mac notification and first place in the apply order, ahead of top picks, because they can't wait.
- **Result:** found and fixed a date bug that read "2 Jan 2027" as Jan 20. Only 37 of about 1,700 saved postings state a deadline, so an audit of missed wordings is on the roadmap.
- **Commits:** `29c692a`, `8b77a94`, `68e5b1f`

## Dec 15, 2026: Email checking gets a safe preview (item 0)
- **Problem:** Check Email could match a company on one word of a sender's name ("Sam Smith" matched Smith+Nephew). These fixes and two diagnostic tools existed only on one Mac, outside git.
- **Decision:** the first run is a preview that saves nothing. A match needs the whole company name or the company's email domain.
- **Result:** tests confirm that a preview changes no data and that the old code had the name bug. Both diagnostic tools are now in git with start-up tests. Not yet tried on a real inbox.
- **Commits:** `c7d7da3`, `93d0679`
