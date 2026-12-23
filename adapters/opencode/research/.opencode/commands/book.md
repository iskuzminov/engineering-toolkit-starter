---
description: Review a book/PDF, catalog accepted books and create a book card
agent: researcher
---
Use the `research-workflow` skill. Read `workspace/Interests.md` first (copy it from the skill template if missing).

Review the book or PDF at $ARGUMENTS.

First pass: inspect metadata and table of contents, skim the structure, and assess actuality, difficulty/level, relevance to interests and material quality. If the book is rejected (outdated, too basic or irrelevant), explain why and make no file changes: do not copy/move the PDF, do not create a card, do not update `Interests.md`.

If accepted: normalize the filename to `YYYY - Author - Title.pdf` using the skill's fallbacks, move/copy it without overwriting into `workspace/Attachments/Books/`, create `workspace/Books/<same stem>.md` with the book card template (assessment, summary, topics, reading notes), and update `workspace/Interests.md`. Report any file or interest changes. Ask before overwriting or replacing an existing book note or PDF.
