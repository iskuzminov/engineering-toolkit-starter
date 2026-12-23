---
description: Create a knowledge note with metadata and a detailed Russian summary for an article
agent: researcher
---
Use the `research-workflow` and `technical-research` skills. Read `workspace/Interests.md` first (copy it from the skill template if missing).

Create an article note for $ARGUMENTS.

Extract metadata (title, author, publication date if available, access date), then write a detailed Russian mini-summary preserving the article's structure and arguments, key points, and practical takeaways. Distinguish facts from interpretation and include the source URL. Save the note to `workspace/Articles/YYYY-MM-DD - <Title>.md` following the skill's template and filename rules.

Check for an existing note first; update instead of duplicating. Update `workspace/Interests.md` with any genuinely new topics/keywords/languages/technologies/tools and report those additions. Never overwrite an existing note silently.
