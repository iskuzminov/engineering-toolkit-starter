# Engineering Toolkit: Bootstrap MVP

This is the first, intentionally small implementation of the agreed monorepo. It installs the Research profile into an **independent directory**. It does not clone the toolkit repository or install Obsidian.

## Prerequisites
Python 3.10+ and `pip install -r requirements.txt` (PyYAML).

## Try it
From the toolkit repository root:

```bash
python -m toolkit.cli install research --target ../my-research --dry-run
python -m toolkit.cli install research --target ../my-research
python -m toolkit.cli status --target ../my-research
python -m unittest discover -s tests -v
```

Open `../my-research` in OpenCode; its Obsidian vault directory is `../my-research/workspace`. If desired, initialize a separate Git repository **inside** `../my-research` after installation.

## Guarantees of MVP
- The workspace is not a clone/submodule of this repo.
- The only created vault content is the directory skeleton; `.obsidian` is NOT created yet.
- Toolkit-managed files are tracked by SHA-256 in `.toolkit/state.json`.
- Re-running install is idempotent; changed managed files are never overwritten automatically.
- User content in `workspace/` is never modified by this installer.
- `--dry-run` never creates target files.

## Next milestone
Obsidian environment inspection, explicit installation consent, validated Cupertino theme / Notebook Navigator installation, font checks, and selective config migration. `update` and GitHub Releases will be implemented after bootstrap tests.
