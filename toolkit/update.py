"""Research Update Engine v0.3: upgrade an installed workspace safely.

The update is deterministic and recoverable:
- the fresh plan compares the manifest version and recorded SHA-256 hashes with
  the files present in the target;
- user-modified managed files are reported as conflicts; nothing is written
  unless they are resolved explicitly with ``resolve='keep'`` or
  ``resolve='overwrite'``;
- every mutation is preceded by a backup under ``.toolkit/backups/<id>/`` with
  a copy of overwritten files and the previous state snapshot;
- ``rollback`` restores the backup and removes files created by the update.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Optional
import uuid
import yaml

from .common import ROOT, STATE_PATH, digest, read_state, write_state


class UpdateError(ValueError):
    """Raised for invalid update or rollback operations."""


def relative_path(value: str) -> Path:
    p = Path(value)
    if p.is_absolute() or not p.parts or '..' in p.parts or any(part == '.' for part in p.parts):
        raise UpdateError(f'Unsafe relative path: {value}')
    return p


def safe_destination(target: Path, rel: str) -> Path:
    rel_path = relative_path(rel)
    cur = target
    for part in rel_path.parts:
        cur = cur / part
        if cur.is_symlink():
            raise UpdateError(f'Symlink in destination: {rel}')
    return cur


def load_manifest(profile: str, root: Optional[Path] = None) -> dict:
    source_root = Path(root).expanduser().resolve() if root is not None else ROOT
    if profile != 'research':
        raise UpdateError(f'Unsupported profile: {profile}')
    path = source_root / 'toolkits' / profile / 'manifest.yaml'
    if not path.is_file():
        raise UpdateError(f'Manifest not found: {path}')
    manifest = yaml.safe_load(path.read_text(encoding='utf-8'))
    toolkit = manifest.get('toolkit') if isinstance(manifest, dict) else None
    if (
        not isinstance(manifest, dict)
        or manifest.get('schemaVersion') != '1'
        or not isinstance(toolkit, dict)
        or toolkit.get('id') != profile
    ):
        raise UpdateError('Unsupported manifest')
    return manifest


def _check_independent(target: Path, root: Path) -> None:
    if target == root or root in target.parents or target in root.parents:
        raise UpdateError('Target must be independent from toolkit source')


def plan_update(profile: str, target: Path, resolve: str = 'abort', root: Optional[Path] = None) -> dict:
    if resolve not in ('abort', 'keep', 'overwrite'):
        raise UpdateError(f'Unknown conflict resolution: {resolve}')
    source_root = Path(root).expanduser().resolve() if root is not None else ROOT
    target = Path(target).expanduser().resolve()
    _check_independent(target, source_root)
    manifest = load_manifest(profile, source_root)
    state = read_state(target)
    if not state or state.get('toolkit', {}).get('id') != profile:
        raise UpdateError(f'Target is not an installed {profile} workspace; run install first')

    old_files = state.get('files', {}) if isinstance(state.get('files'), dict) else {}
    from_version = str(state.get('toolkit', {}).get('version', ''))
    to_version = str(manifest['toolkit']['version'])

    actions: list[tuple[str, str]] = []
    conflicts: list[str] = []
    writes: list[tuple[str, bytes, str]] = []
    new_files: dict[str, str] = {}
    managed: set[str] = set()

    for entry in manifest['install']['managed']:
        src_rel = relative_path(entry['source'])
        rel = relative_path(entry['target']).as_posix()
        managed.add(rel)
        src = source_root / src_rel
        if not src.is_file() or src.is_symlink():
            raise UpdateError(f'Missing or unsafe source: {src_rel.as_posix()}')
        dst = safe_destination(target, rel)
        new_hash = digest(src.read_bytes())
        old_hash = old_files.get(rel)

        if dst.is_dir():
            actions.append(('conflict', rel))
            conflicts.append(rel)
            continue
        if not dst.exists():
            actions.append(('create', rel))
            writes.append((rel, src.read_bytes(), new_hash))
            new_files[rel] = new_hash
            continue

        current = digest(dst.read_bytes())
        if current == new_hash:
            actions.append(('unchanged', rel))
            new_files[rel] = new_hash
        elif old_hash and current == old_hash:
            actions.append(('replace', rel))
            writes.append((rel, src.read_bytes(), new_hash))
            new_files[rel] = new_hash
        elif resolve == 'overwrite':
            actions.append(('replace', rel))
            writes.append((rel, src.read_bytes(), new_hash))
            new_files[rel] = new_hash
        elif resolve == 'keep':
            # Preserve the user's version and stop tracking it as managed so
            # later updates will never overwrite it silently.
            actions.append(('keep', rel))
        else:
            actions.append(('conflict', rel))
            conflicts.append(rel)

    for rel in sorted(old_files):
        if rel not in managed:
            actions.append(('orphan', rel))

    new_state = dict(state)
    new_state['files'] = new_files
    toolkit_state = dict(state.get('toolkit', {}))
    toolkit_state.update({'id': profile, 'version': to_version})
    new_state['toolkit'] = toolkit_state

    state_changed = new_state != state
    return {
        'target': target,
        'actions': actions,
        'conflicts': conflicts,
        'writes': writes,
        'from_version': from_version,
        'to_version': to_version,
        'old_state': state,
        'new_state': new_state,
        'up_to_date': not writes and not state_changed,
        'state_changed': state_changed,
    }


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _create_backup(
    target: Path,
    profile: str,
    old_state: dict,
    from_version: str,
    to_version: str,
    changed: list[tuple[str, Optional[bytes], str]],
) -> str:
    backup_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:6]
    backup_dir = target / '.toolkit' / 'backups' / backup_id
    entries = []
    for rel, original, applied_hash in changed:
        entry: dict = {'path': rel, 'appliedSha256': applied_hash}
        if original is not None:
            dest = backup_dir / 'files' / relative_path(rel)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(original)
            entry.update({'existed': True, 'sha256': digest(original), 'file': f'files/{rel}'})
        else:
            entry['existed'] = False
        entries.append(entry)
    meta = {
        'schemaVersion': '1',
        'id': backup_id,
        'createdAt': _utc_now(),
        'toolkit': profile,
        'fromVersion': from_version,
        'toVersion': to_version,
        'entries': entries,
        'state': old_state,
    }
    backup_dir.mkdir(parents=True, exist_ok=True)
    (backup_dir / 'backup.json').write_text(
        json.dumps(meta, indent=2, ensure_ascii=False) + '\n', encoding='utf-8'
    )
    return backup_id


def _atomic_write(dst: Path, data: bytes) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f'.{dst.name}.tmp')
    tmp.write_bytes(data)
    tmp.replace(dst)


def update(profile: str, target: Path, dry_run: bool = False, resolve: str = 'abort', root: Optional[Path] = None) -> int:
    plan = plan_update(profile, target, resolve, root)
    target = plan['target']
    if plan['from_version'] != plan['to_version']:
        print(f"version   {plan['from_version']} -> {plan['to_version']}")
    for action, rel in plan['actions']:
        print(f'{action:9} {rel}')
    if plan['conflicts']:
        print('Conflicts detected. No files were written.', file=sys.stderr)
        print('Resolve with --resolve keep or --resolve overwrite.', file=sys.stderr)
        return 2
    if dry_run:
        print('Dry run: no changes made')
        return 0
    if plan['up_to_date']:
        print('Already up to date')
        return 0

    changed: list[tuple[str, Optional[bytes], str]] = []
    for rel, _, new_hash in plan['writes']:
        dst = safe_destination(target, rel)
        original = dst.read_bytes() if dst.is_file() else None
        changed.append((rel, original, new_hash))
    backup_id = _create_backup(
        target, profile, plan['old_state'], plan['from_version'], plan['to_version'], changed
    )
    for rel, data, new_hash in plan['writes']:
        if digest(data) != new_hash:
            raise UpdateError(f'Checksum mismatch for {rel}')
        _atomic_write(safe_destination(target, rel), data)
    write_state(target, plan['new_state'])
    print(f'Update complete; backup {backup_id}')
    return 0


def list_backups(target: Path) -> list[tuple[Path, dict]]:
    root = Path(target).expanduser().resolve() / '.toolkit' / 'backups'
    if not root.is_dir():
        return []
    backups: list[tuple[Path, dict]] = []
    for entry in sorted(root.iterdir(), key=lambda p: p.name):
        meta_path = entry / 'backup.json'
        if entry.is_dir() and meta_path.is_file():
            backups.append((entry, json.loads(meta_path.read_text(encoding='utf-8'))))
    return backups


def rollback(
    target: Path,
    backup_id: Optional[str] = None,
    dry_run: bool = False,
    force: bool = False,
) -> int:
    target = Path(target).expanduser().resolve()
    backups = list_backups(target)
    if backup_id is not None:
        matches = [(d, m) for d, m in backups if m.get('id') == backup_id or d.name == backup_id]
        if not matches:
            raise UpdateError(f'Backup not found: {backup_id}')
        backup_dir, meta = matches[0]
        if meta.get('rolledBackAt'):
            raise UpdateError(f'Backup already rolled back: {backup_id}')
    else:
        active = [(d, m) for d, m in backups if not m.get('rolledBackAt')]
        if not active:
            raise UpdateError('No backups available to roll back')
        backup_dir, meta = active[-1]

    resolved: list[tuple[str, str, Optional[bytes]]] = []
    problems: list[str] = []
    for entry in meta.get('entries', []):
        rel = entry['path']
        dst = safe_destination(target, rel)
        applied_hash = entry.get('appliedSha256')
        current_ok = True
        if dst.is_file() and not force and applied_hash:
            current_ok = digest(dst.read_bytes()) == applied_hash
        elif dst.is_file() and force:
            current_ok = True
        if not current_ok:
            problems.append(rel)
        if entry.get('existed'):
            backup_file = backup_dir / relative_path(entry['file'])
            if not backup_file.is_file():
                raise UpdateError(f'Backup file missing: {entry["file"]}')
            data = backup_file.read_bytes()
            if digest(data) != entry.get('sha256'):
                raise UpdateError(f'Backup checksum mismatch: {rel}')
            resolved.append(('restore', rel, data))
        else:
            resolved.append(('remove', rel, None))

    if problems:
        raise UpdateError(
            'Files were modified after the update: ' + ', '.join(problems) + '; use --force to roll back anyway'
        )

    for action, rel, _ in resolved:
        print(f'{action:9} {rel}')
    print(f'state     {STATE_PATH.as_posix()}')
    if dry_run:
        print('Dry run: no changes made')
        return 0

    for action, rel, data in resolved:
        dst = safe_destination(target, rel)
        if action == 'restore':
            _atomic_write(dst, data)
        elif dst.is_file():
            dst.unlink()
    write_state(target, meta['state'])
    meta['rolledBackAt'] = _utc_now()
    (backup_dir / 'backup.json').write_text(
        json.dumps(meta, indent=2, ensure_ascii=False) + '\n', encoding='utf-8'
    )
    print(f'Rollback complete (backup {meta["id"]})')
    return 0
