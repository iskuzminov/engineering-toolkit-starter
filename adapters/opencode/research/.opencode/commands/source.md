---
description: Add or update a tracked source in the source registry
agent: researcher
---
Use the `research-workflow` skill. Read `workspace/Interests.md` first (copy it from the skill template if missing).

Add or update the source at $ARGUMENTS.

Inspect the source, determine what it publishes, why it is relevant to the user's interests and what should be watched. Create or update `workspace/Sources/<Name>.md` with the source template (`type: source`, `url`, `cadence`, `status`, `last_checked`, interests, tags, что отслеживать). If the source is irrelevant, report why and write nothing.

Update `workspace/Interests.md` only if the accepted source introduces genuinely new topics/tools. Monitoring automation is not part of this command. Never overwrite existing content silently.
