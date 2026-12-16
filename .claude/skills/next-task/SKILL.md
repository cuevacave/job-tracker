---
name: next-task
description: Work on the next roadmap item, start to finish, one item per session. Use when the user types /next-task.
disable-model-invocation: true
---

# Next task

Follow CLAUDE.md throughout. Work on exactly one item.

a. Read docs/ROADMAP.md and take the first unchecked item only.
b. Plan it and wait for my OK.
c. Build it, run pytest, show me the evidence (test output, screenshots), and commit.
d. Install with /install-mac. Then tell me exactly what to try on my board to check the feature, and wait.
e. If I report a problem, fix it, commit, reinstall, and ask me to check again.
f. Only after I say it works: tick the item, push, write the Project Log entry with /log-session, and stop. Don't start the next item.

Notes:
- "Push" means `git push origin update-30`, then check that GitHub's tests passed for that commit. Never merge, tag or publish a release.
- If the item doesn't change the app (for example, an [RB] item, or item 0, whose files are already in my folder), say so instead of installing, and follow what the item itself says.
