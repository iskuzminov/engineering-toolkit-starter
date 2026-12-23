---
description: Quickly triage a link and decide whether to drop, queue or promote it
agent: researcher
---
Use the `research-workflow` skill. Read `workspace/Interests.md` first (copy it from the skill template if missing).

Triage $ARGUMENTS.

Inspect the source, identify its type (article, book, tool, source, topic), and briefly assess relevance to the user's interests, quality, novelty and required depth. Choose exactly one outcome:

- `drop`: report why it is not worth keeping. Write no files, do not add it to `Inbox.md`, and do not change `Interests.md`.
- `queue`: append one row to `workspace/Inbox.md` with the date, type, title, link, short reason for deferring and the suggested next command. Do not create a full note yet.
- `promote`: recommend the exact next command (`/article`, `/book`, `/tool` or `/study`) with the link/topic. Do not create the full note here.

Do not overwrite existing files.
