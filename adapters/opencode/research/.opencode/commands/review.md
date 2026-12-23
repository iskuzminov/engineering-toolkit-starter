---
description: Review books, sources or inbox for staleness and outdated items
agent: researcher
---
Use the `research-workflow` skill. Read `workspace/Interests.md` first (copy it from the skill template if missing).

Review $ARGUMENTS (an area: `books`, `sources`, `queue`, or all if omitted).

- books: check relevance/actuality, update `last_reviewed`, and mark outdated books with `status: outdated` instead of deleting them.
- sources: update `last_checked` and append a short entry to the source's check log.
- queue: inspect aged items in `workspace/Inbox.md` and propose processing or removal. Remove items only after user confirmation.
- all: do the checks above in a compact report.

Do not rewrite summaries or delete files unless the user explicitly approves. Report every changed file and status.
