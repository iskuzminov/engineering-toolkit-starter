# Engineering Toolkit: Personal Engineering Toolkit

A portable, versioned AI toolkit monorepo. The Research profile is implemented first; OpenCode is one adapter, while instructions, skills, commands and data stay in open, portable formats.

## Prerequisites
Python 3.10+ and `pip install -r requirements.txt` (PyYAML).

## Try it
From the toolkit repository root:

```bash
python -m toolkit.cli install research --target ../my-research --dry-run
python -m toolkit.cli install research --target ../my-research
python -m toolkit.cli bootstrap research --target ../my-research --dry-run
python -m toolkit.cli bootstrap research --target ../my-research
python -m toolkit.cli bootstrap research --target ../my-research --install-fonts
python -m toolkit.cli update research --target ../my-research --dry-run
python -m toolkit.cli update research --target ../my-research
python -m toolkit.cli rollback --target ../my-research
python -m toolkit.cli status --target ../my-research
python -m toolkit.cli package research --output dist
python -m unittest discover -s tests -v
```

Open `../my-research` in OpenCode; its Obsidian vault directory is `../my-research/workspace`. If desired, initialize a separate Git repository **inside** `../my-research` after installation.

## Research Workspace
```text
my-research/
├── AGENTS.md
├── .agents/                    # portable skills
├── .opencode/                  # OpenCode adapter + commands
├── .toolkit/state.json         # installed version + managed file hashes
└── workspace/                  # Obsidian Vault
    ├── .obsidian/              # created by bootstrap
    ├── Interests.md            # prefilled interest map (agent-maintained)
    ├── Inbox.md                # accepted/deferred queue
    ├── Books/
    ├── Articles/
    ├── Research/
    ├── Tools/
    ├── Sources/
    └── Attachments/
        └── Books/
```

OpenCode commands: `/study`, `/triage`, `/article`, `/book`, `/tool`, `/source`, `/review`.

- The workspace is not a clone/submodule of this repo.
- `install` copies the Research profile: agent instructions, `technical-research` and `research-workflow` skills (with note templates), OpenCode commands and the Obsidian vault directory skeleton, and seeds `workspace/Interests.md` and `workspace/Inbox.md` if missing (seeds are user content and never tracked or overwritten). It does not clone the toolkit repository or install Obsidian.
- `bootstrap` configures the existing `workspace/` as an Obsidian Vault without touching user knowledge.
- `update` upgrades an installed workspace to the manifest version: it previews create/replace/unchanged/conflict/orphan actions, aborts on user-modified managed files by default (`--resolve keep` keeps the user version and stops tracking it, `--resolve overwrite` backs it up and replaces it), writes a backup to `.toolkit/backups/<id>/` before any mutation and reports the backup id.
- `rollback` restores the latest backup (or `--backup <id>`): previous file contents, removes files created by the update and restores the `.toolkit/state.json` snapshot; `--force` is required if a file was modified after the update. `--dry-run` previews without writes.
- Managed files are tracked by SHA-256 in `.toolkit/state.json`.
- Re-running install/bootstrap/update is idempotent; changed managed files are never overwritten automatically.
- User content in `workspace/` is never modified by the installer, and `.obsidian` is not created during `install`.
- `--dry-run` never creates target files.
- `package` builds a deterministic portable zip (`dist/<profile>-v<version>.zip`) plus a sha256sum-compatible `.sha256` sidecar. The archive mirrors the source layout and adds a `release.json` manifest with per-file hashes.
- `install`, `bootstrap` and `update` accept `--release <zip|dir|https-url> [--sha256 <hash>]`: a local zip or extracted directory is used directly, and an HTTPS URL is downloaded and verified against `--sha256` or the companion `<url>.sha256` file. Archives are extracted to the content-addressed cache (`<cache>/releases/<sha256>/`), validated against `release.json`, and unsafe entries (absolute paths, `..`, backslashes, symlinks) are rejected.
- `.github/workflows/release.yml` runs tests, packages the profile and publishes the zip/sidecar to GitHub Releases on `v*` tags (or manual dispatch).

## Obsidian Preset v1
| Purpose | Choice |
|---|---|
| Theme | **Minimal** |
| Navigation | **Notebook Navigator** |
| Visual notes | **Excalidraw** |
| Interface font | **Golos Text** |
| Body font | **IBM Plex Sans** |
| Monospace text and code | **JetBrains Mono** |
| Serif headings | **Source Serif 4** (CSS snippet) |

The four font families and their OFL licenses are vendored in the repository under `toolkits/research/assets/fonts/` (pinned `google/fonts` commit, SHA-256 in `obsidian.yaml`). Bootstrap copies and verifies them in `.toolkit/fonts/`, reports whether each family is available in the OS, and `--install-fonts` installs missing fonts into the user font directory. Minimal, Notebook Navigator and Excalidraw are fetched from pinned GitHub Releases into the verified asset cache during bootstrap; `--dry-run` only reports planned downloads.

## Status and roadmap
- **Bootstrap MVP v0.1.0:** implemented and verified.
- **Research Bootstrap v0.2:** implemented and verified — Obsidian environment detection, `toolkits/research/config/obsidian.yaml`, vendored fonts, pinned theme/plugin releases, safe `.obsidian/` configuration, preservation of user changes, `--dry-run`, `--install-fonts`, result report and tests for clean/repeated initialization.
- **Research Update Engine v0.3:** implemented and verified — manifest version tracking, hash-based preview (create/replace/unchanged/conflict/orphan), explicit conflict resolution (`--resolve keep|overwrite`), backups under `.toolkit/backups/<id>/`, rollback with post-update edit protection (`--force`) and tests for preview/apply/conflict/keep/overwrite/orphan/rollback.
- **Research Release Pipeline v0.4:** implemented and verified — deterministic self-contained profile ZIP (`package`) with sha256 sidecar, standalone `install`/`bootstrap`/`update` from release (`--release` local zip/dir/HTTPS URL, `--sha256`, `release.json` verification, safe extraction, content-addressed cache), GitHub Release workflow, tests; manifest/profile version bumped to `0.4.0`.
- **Research Workflows v0.5:** implemented — living interest map (`workspace/Interests.md`, prefilled and agent-maintained), accepted-only `Inbox.md` queue, granular OpenCode commands (`/study`, `/triage`, `/article`, `/book`, `/tool`, `/source`, `/review`), `research-workflow` skill with note templates (article, book, tool, research hub, source)/naming rules, separate `Tools/`, `Sources/`, `Attachments/Books/` directories, deterministic book PDF normalization; monitoring automation remains manual.
- **Next:** monitoring automation, Architecture/Development profiles with per-profile releases.
