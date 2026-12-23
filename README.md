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
python -m toolkit.cli status --target ../my-research
python -m unittest discover -s tests -v
```

Open `../my-research` in OpenCode; its Obsidian vault directory is `../my-research/workspace`. If desired, initialize a separate Git repository **inside** `../my-research` after installation.

## Research Workspace
```text
my-research/
├── AGENTS.md
├── .agents/                    # portable skills
├── .opencode/                  # OpenCode adapter
├── .toolkit/state.json         # installed version + managed file hashes
└── workspace/                  # Obsidian Vault
    ├── .obsidian/              # created by bootstrap
    ├── Books/
    ├── Articles/
    ├── Research/
    └── Attachments/
```

- The workspace is not a clone/submodule of this repo.
- `install` copies the Research profile: agent instructions, `technical-research` skill, `/study` command and the Obsidian vault directory skeleton. It does not clone the toolkit repository or install Obsidian.
- `bootstrap` configures the existing `workspace/` as an Obsidian Vault without touching user knowledge.
- Managed files are tracked by SHA-256 in `.toolkit/state.json`.
- Re-running install/bootstrap is idempotent; changed managed files are never overwritten automatically.
- User content in `workspace/` is never modified by the installer, and `.obsidian` is not created during `install`.
- `--dry-run` never creates target files.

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
- **Next:** update engine (versions, hashes, preview, conflict resolution, backups, rollback), independent ZIP releases via GitHub Releases for Research/Architecture/Development, research workflows (knowledge base, books/PDF import, monitoring) and Architecture/Development profiles.
