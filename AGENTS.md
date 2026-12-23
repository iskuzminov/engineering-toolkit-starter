# Repository Agent Guide

## Commands
Run from repo root (Python 3.10+, `pip install -r requirements.txt` for PyYAML):
- Install profile: `python -m toolkit.cli install research --target ../my-research` (`--dry-run` to preview without writes)
- Bootstrap Obsidian Vault: `python -m toolkit.cli bootstrap research --target ../my-research` (`--dry-run` to preview; optional `--install-fonts` installs verified fonts into the user font directory)
- Inspect installed state: `python -m toolkit.cli status --target ../my-research`
- Update workspace: `python -m toolkit.cli update research --target ../my-research [--dry-run] [--resolve abort|keep|overwrite]`
- Roll back update: `python -m toolkit.cli rollback --target ../my-research [--backup <id>] [--dry-run] [--force]`
- Package release: `python -m toolkit.cli package research --output dist [--dry-run]`
- Install/bootstrap/update from release: add `--release <zip|dir|https-url> [--sha256 <hash>]` (bootstrap also has `--cache-dir`; default cache comes from `TOOLKIT_CACHE_DIR` or OS cache dir)
- All tests: `python -m unittest discover -s tests -v`
- Single test: `python -m unittest tests.test_bootstrap.BootstrapTests.test_dry_run -v`
- Bootstrap tests: `python -m unittest tests.test_bootstrap_obsidian -v`
- Update tests: `python -m unittest tests.test_update -v`
- Release tests: `python -m unittest tests.test_release -v`
- No lint, typecheck, or formatter config exists; verification is the unittest suite.

## Architecture and source of truth
- `toolkit/cli.py` is the CLI entrypoint; `toolkit/__main__.py` delegates to `cli.main`, so both `python -m toolkit` and `python -m toolkit.cli` work. `toolkit/obsidian.py` contains Research Bootstrap v0.2 (environment detection, asset fetch/verification, safe Obsidian config merge/reporting). `toolkit/update.py` contains Research Update Engine v0.3 (hash/version planning, conflict resolution, backups, rollback). `toolkit/release.py` contains Research Release Pipeline v0.4 (deterministic profile ZIP packaging, checksum sidecar, release verification, safe extraction and cached source resolution). `toolkits/research/manifest.yaml` `toolkit.version` tracks the installed profile version in `.toolkit/state.json`. `.github/workflows/release.yml` publishes profile archives to GitHub Releases on `v*` tags (manual dispatch derives the tag from `toolkits/research/manifest.yaml`).
- `toolkits/research/manifest.yaml` defines the Research install profile: `schemaVersion: "1"`, toolkit id must match profile, `install.managed` maps repo source paths to relative target paths, and `workspace.directories` defines the vault skeleton. Only the `research` profile exists; it is also hardcoded in CLI `choices` and `load_manifest`/`collect_release_files` guards, so adding a profile touches those too.
- `toolkits/research/config/obsidian.yaml` is the Obsidian Preset v1 config (theme Minimal, Notebook Navigator, Excalidraw, four fonts, `source-serif-headings` snippet). Asset versions, URLs, target paths and SHA-256 checksums live there; do not hardcode asset URLs/hashes elsewhere. Font files and OFL licenses are vendored under `toolkits/research/assets/fonts/` and referenced via `file:` entries; if a vendored file changes, update its SHA-256 in the same config.
- Every `install.managed.source` must be a regular file (not a symlink) in this repo; adding a managed file generally means adding both the source and its manifest entry. Non-managed files are ignored.
- `adapters/opencode/research/` holds templates copied into installed workspaces (`AGENTS.md`, `.opencode/agents/researcher.md`, `.opencode/commands/study.md`). Do not treat `adapters/opencode/research/AGENTS.md` as contributor instructions for this repo, even if OpenCode loads it.

## Installer and bootstrap invariants
- `install` targets must be independent of this repo; absolute paths, `..`, and symlinks in managed source/destination paths are rejected. Installs are idempotent and SHA-256 hashes go to `<target>/.toolkit/state.json`.
- `bootstrap` requires an installed Research workspace, detects OS/Obsidian/vault state, and never touches user knowledge in `workspace/`. It must not create `workspace/.obsidian` during `install`; only `bootstrap` configures `.obsidian/`.
- Bootstrap is additive: existing user vault settings and files are compared before writing; user-modified managed assets/JSON settings produce conflicts, are preserved, and are reported rather than silently overwritten.
- Asset downloads are content-addressed by SHA-256 and verified before use; cache location defaults per OS and can be overridden by `TOOLKIT_CACHE_DIR` or bootstrap's `--cache-dir`. Tests must not require network access (pre-populate cache or use local config/fixtures).
- `--dry-run` must not create target files or mutate target state; it reports environment detection and the exact planned actions/conflicts.
- Tests are isolated with temp directories and need no services/network. Preserve existing `tests/test_bootstrap.py` behavior while adding bootstrap coverage for clean/repeated init, conflict preservation, dry-run, config merge, checksum verification and font checks.
- Update invariants: `update` requires an installed workspace, compares manifest version and tracked SHA-256 hashes, and aborts with exit code 2 on user-modified managed files unless `--resolve keep|overwrite` is given. `keep` preserves the user's file and drops it from tracked `files`; `overwrite` backs it up before replacing. Every mutation is preceded by a backup under `.toolkit/backups/<id>/` (`backup.json` holds the previous state snapshot, file copies and hashes). Orphaned tracked files (no longer in the manifest) stay on disk and are removed from tracked state. `rollback` restores the latest active backup (or `--backup`), verifies backup checksums and post-update hashes (`--force` overrides), restores the state snapshot and marks the backup `rolledBackAt`. `--dry-run` for update/rollback makes no writes.
- Release invariants: `package` includes `toolkits/<profile>/manifest.yaml`, every `install.managed.source`, `toolkits/<profile>/config/obsidian.yaml` and every `file:` reference from it (vendored fonts/licenses), plus deterministic `release.json` (sorted files with SHA-256, fixed zip metadata); output is byte-identical across runs/OS. `resolve_source` verifies zip checksum (`--sha256` or sidecar for HTTPS), extracts only safe relative entries into `<cache>/releases/<sha256>/`, and verifies `release.json` hashes/profile/version before use; directories without `release.json` are accepted as source roots. `install`/`update`/`bootstrap` thread an optional `root` source directory so release roots behave exactly like the repo root; tests must not require network (use local zips/dirs).
