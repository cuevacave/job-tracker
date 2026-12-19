---
name: next-task
description: Work on the next roadmap item, or a small batch of related ones, start to finish. Use when the user types /next-task.
disable-model-invocation: true
---

# Next task

Follow CLAUDE.md throughout.

a. Check that GitHub's tests passed for the last push. If they failed, tell me and fix that first.
b. Read docs/ROADMAP.md and take the first unchecked item. If it's small and the next one or two are small and related, propose them as one batch. Never skip ahead.
c. Write one plan for the batch and wait for my OK.
d. Build it, run pytest, show me the evidence (test output, screenshots), and commit: one commit or more per item, with its docs/CHANGELOG.md entry.
e. Install with /install-mac once for the batch. Then give me one short list of what to try on my board, and wait. For restructure items, follow CLAUDE.md instead.
f. If I report a problem, fix it, commit, reinstall, and ask me to check again.
g. Only after I say it works: tick the items I confirmed, fill in their changelog commits, push, and stop. Don't start anything else.

Notes:
- "Push" means `git push origin update-30`, without waiting for GitHub's tests. Never merge, tag or publish a release.
- If the item doesn't change the app (for example, an [RB] item, or item 0, whose files are already in my folder), say so instead of installing, and follow what the item itself says.
