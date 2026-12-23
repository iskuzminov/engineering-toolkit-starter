---
name: research-workflow
description: Knowledge-base conventions for interests, inbox, articles, books, tools, sources, deep dives and reviews.
---
# Research workflow

Use this skill together with `technical-research` whenever creating or updating notes in the installed workspace.

## Workspace layout

```text
workspace/
├── Interests.md          # living map of interests (agent-maintained)
├── Inbox.md              # accepted/deferred items only
├── Research/<Topic>.md   # deep-dive topic hubs
├── Articles/YYYY-MM-DD - <Title>.md
├── Books/YYYY - <Author> - <Title>.md
├── Tools/<Name>.md       # tool/library cheatsheets
├── Sources/<Name>.md     # monitored sources registry
└── Attachments/
    └── Books/YYYY - <Author> - <Title>.pdf
```

Templates live in `.agents/skills/research-workflow/templates/`:
`Interests.md`, `Inbox.md`, `Article.md`, `Book.md`, `Tool.md`, `Research.md`,
`Source.md`. Start new notes from the matching template (fill fields and sections,
replace `<...>` placeholders). If a user seed file is missing (for example after
`update` from an older workspace), copy it from the templates directory first.

## General rules

- Write notes in Russian; keep technical terms and proper names in their original form.
- Check for an existing note before creating a new one; update instead of duplicating.
- Never overwrite existing user notes or files silently. Ask before replacing content
  or deleting an item.
- Deterministic file operations (moving/renaming PDFs) must not destroy existing files.
- Note filenames sanitize characters `\ / : * ? " < > |` to `-`, collapse whitespace,
  trim trailing dots/spaces; keep human-readable titles.
- On name collisions, do not overwrite: ask the user or use the next free ` (2)` suffix.
- Rejected items are never written to disk: no note, no inbox row, no attachment copy.
- All note frontmatter includes `type`, `added`, `updated`, `interests` (list of matching
  interest topics/tools), and `tags`.

## Interests.md

`workspace/Interests.md` is the source of truth for topics used by search, triage and
future monitoring. It contains a fenced `yaml` block with `type`, `updated`, `domains`,
`languages`, `technologies`, `tools`, and optional `keywords`.

When a material is accepted (article, book, tool, source, topic hub):

1. Read `workspace/Interests.md` first.
2. Add any genuinely new domain/topic/keyword/language/technology/tool that the material
   introduces or deepens.
3. Reuse existing canonical names; do not duplicate synonyms; put search aliases in
   `keywords`.
4. Update `updated` to today's date.
5. Report additions in the final response. Do not remove, rename or merge existing
   entries without explicit user approval.

Rejected materials must not modify `Interests.md`.

## Inbox.md

`workspace/Inbox.md` is a Markdown table of **accepted or deferred** items only. Append
one row for items deferred by `/triage`: added date, type, title, link/file, short reason,
and suggested next command. When an item is promoted and processed, remove its inbox row.
Rejected items never enter the inbox.

## Article note

Path: `workspace/Articles/YYYY-MM-DD - <Title>.md` (template: `templates/Article.md`)

Frontmatter: `type: article`, `title`, `url`, `author`, `published`, `accessed`,
`added`, `updated`, `status: read`, `interests`, `tags`.

Body sections: краткое резюме (2–4 предложения), ключевые тезисы, подробный пересказ
содержимого на русском (mini-версия с сохранением структуры и аргументов),
практические выводы, связанные темы. Record uncertainty and quotes with source links.

## Book review and card

Before writing anything for `/book <pdf>`:

1. Inspect metadata and table of contents; skim the structure.
2. Assess actuality, difficulty/level, relevance to interests, and material quality.
3. If the book is rejected (outdated, too basic, irrelevant), report the reasons and
   **write nothing**: do not move the PDF and do not create a card.

If accepted, normalize the filename to `YYYY - Author - Title.pdf` (fallbacks: missing
year -> `Author - Title.pdf`, missing author -> `YYYY - Title.pdf`), move it to
`workspace/Attachments/Books/`, and create `workspace/Books/<same stem>.md` from
`templates/Book.md`.

Book card frontmatter: `type: book`, `title`, `author`, `year`, `file`,
`added`, `updated`, `last_reviewed`, `status` (`candidate|queued|reading|reference|outdated`),
`interests`, `tags`, plus assessment fields (`actuality`, `difficulty`, `quality`).

Body sections: оценка (актуальность, сложность, качество), краткое саммари,
список тем/оглавление, зачем читать и что изучать, заметки по ходу чтения, вопросы,
статус устаревания.

## Tool cheatsheet

Path: `workspace/Tools/<Name>.md` (template: `templates/Tool.md`)

Frontmatter: `type: tool`, `name`, `url` (if known), `added`, `updated`, `interests`,
`tags`.

Body sections: назначение, установка/настройка, ключевые команды или API, примеры,
подводные камни, личный опыт использования, связанные материалы и источники.

## Deep-dive topic hub

Path: `workspace/Research/<Topic>.md` (template: `templates/Research.md`)

Frontmatter: `type: research`, `topic`, `added`, `updated`, `status`
(`active|paused|done`), `interests`, `tags`.

Body sections: цель/вопрос, ключевые возможности, карта источников (ссылка, тип,
дата, статус изучения), план изучения (чеклист), эксперименты и практика,
открытые вопросы, выводы. Collect sources first, then study key capabilities before
narrow details; link related articles, books and tools.

## Source registry

Path: `workspace/Sources/<Name>.md` (template: `templates/Source.md`)

Frontmatter: `type: source`, `name`, `url`, `added`, `updated`, `last_checked`,
`cadence`, `status` (`active|paused`), `interests`, `tags`.

Body sections: что публикует, почему интересен, что отслеживать, журнал проверок.
Monitoring automation is out of scope for this version: `/review` updates `last_checked`
manually.

## Review

`/review [books|sources|queue]` updates existing files only:

- books: check relevance/actuality, set `last_reviewed`, mark `status: outdated` instead
  of deleting; do not rewrite the summary unless asked.
- sources: set `last_checked` and append a short журнал проверок entry.
- queue: show aged inbox items and propose processing or removal (removal only after
  confirmation).
