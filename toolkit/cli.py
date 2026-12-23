"""Safe, deterministic Research Toolkit installer, bootstrap, update and release CLI (v0.4)."""
import argparse
import json
from pathlib import Path
import sys
import yaml

from .common import ROOT, STATE_PATH, digest, read_state, write_state


def relative_path(value: str) -> Path:
    p = Path(value)
    if p.is_absolute() or not p.parts or '..' in p.parts or any(part == '.' for part in p.parts):
        raise ValueError(f'Unsafe relative path: {value}')
    return p


def _source_root(root=None) -> Path:
    return Path(root).expanduser().resolve() if root is not None else ROOT


def load_manifest(profile: str, root=None) -> dict:
    if profile != 'research':
        raise ValueError('MVP supports only research')
    path = _source_root(root) / 'toolkits' / profile / 'manifest.yaml'
    manifest = yaml.safe_load(path.read_text(encoding='utf-8'))
    if manifest.get('schemaVersion') != '1' or manifest['toolkit']['id'] != profile:
        raise ValueError('Unsupported manifest')
    return manifest


def plan(profile: str, target: Path, root=None):
    source_root = _source_root(root)
    manifest = load_manifest(profile, root=root)
    state = read_state(target)
    if state and state.get('toolkit', {}).get('id') != profile:
        raise ValueError('Different toolkit is already installed here')
    actions = []
    for entry in manifest['install']['managed']:
        src_rel, dst_rel = relative_path(entry['source']), relative_path(entry['target'])
        src = source_root / src_rel
        dst = target / dst_rel
        if not src.is_file() or src.is_symlink():
            raise ValueError(f'Missing or unsafe source: {src_rel}')
        # Prevent writing through symlinks in target parent chain.
        if any(p.is_symlink() for p in [dst, *list(dst.parents)[:len(dst_rel.parts)] ]):
            raise ValueError(f'Symlink in destination: {dst_rel}')
        newhash = digest(src.read_bytes())
        oldhash = state.get('files', {}).get(dst_rel.as_posix())
        if not dst.exists():
            action = 'create'
        elif not dst.is_file():
            action = 'conflict'
        else:
            current = digest(dst.read_bytes())
            if current == newhash:
                action = 'unchanged'
            elif oldhash and current == oldhash:
                action = 'replace'
            else:
                action = 'conflict'
        actions.append((action, src, dst, dst_rel.as_posix(), newhash))
    dirs = [relative_path(manifest['workspace']['root']) / relative_path(d) for d in manifest['workspace']['directories']]
    dirs.append(relative_path(manifest['workspace']['root']))
    seeds = []
    for entry in manifest['workspace'].get('seed', []):
        src_rel, dst_rel = relative_path(entry['source']), relative_path(entry['target'])
        src = source_root / src_rel
        if not src.is_file() or src.is_symlink():
            raise ValueError(f'Missing or unsafe seed source: {src_rel}')
        seeds.append((src, target / dst_rel, dst_rel.as_posix()))
    return manifest, state, actions, dirs, seeds

def install(profile: str, target: Path, dry_run: bool, *, root=None):
    target = target.expanduser().resolve()
    source_root = _source_root(root)
    if target == source_root or source_root in target.parents or target in source_root.parents:
        raise ValueError('Target must be independent from toolkit source')
    manifest, oldstate, actions, dirs, seeds = plan(profile, target, root=root)
    for action, _, _, name, _ in actions:
        print(f'{action:9} {name}')
    for d in dirs:
        print(f'ensure-dir {d.as_posix()}')
    for src, dst, name in seeds:
        if dst.exists() or dst.is_symlink():
            continue
        if any(p.is_symlink() for p in [dst, *list(dst.parents)[:len(Path(name).parts)]]):
            raise ValueError(f'Symlink in destination: {name}')
        print(f'seed      {name}')
    if any(a[0] == 'conflict' for a in actions):
        print('Conflicts detected. No files were written.', file=sys.stderr)
        return 2
    if dry_run:
        print('Dry run: no changes made')
        return 0
    target.mkdir(parents=True, exist_ok=True)
    for d in dirs:
        (target / d).mkdir(parents=True, exist_ok=True)
    for src, dst, name in seeds:
        if not dst.exists() and not dst.is_symlink():
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(src.read_bytes())
    tracked = dict(oldstate.get('files', {}))
    for action, src, dst, name, newhash in actions:
        if action in ('create', 'replace'):
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(src.read_bytes())
        tracked[name] = newhash
    state = dict(oldstate)
    state.update({'schemaVersion': '1', 'toolkit': {'id': profile, 'version': manifest['toolkit']['version']}, 'files': tracked})
    write_state(target, state)
    print('Installation complete')
    return 0


def _resolve_root(profile: str, release=None, cache_dir=None, sha256=None):
    if not release:
        return None
    from .release import resolve_source
    return resolve_source(release, profile, cache_dir=cache_dir, sha256=sha256)


def bootstrap_profile(
    profile: str, target: Path, dry_run: bool, install_fonts: bool = False, cache_dir=None,
    release=None, sha256=None,
) -> int:
    from .obsidian import bootstrap
    root = _resolve_root(profile, release, cache_dir, sha256)
    return bootstrap(profile, target, dry_run=dry_run, install_fonts=install_fonts, cache_dir=cache_dir, root=root)


def update_profile(
    profile: str, target: Path, dry_run: bool, resolve: str = 'abort',
    release=None, sha256=None,
) -> int:
    from .update import update
    root = _resolve_root(profile, release, None, sha256)
    return update(profile, target, dry_run=dry_run, resolve=resolve, root=root)


def package_profile(profile: str, output_dir: Path, dry_run: bool = False) -> int:
    from .release import package
    return package(profile, output_dir, dry_run=dry_run)


def rollback_target(target: Path, backup_id=None, dry_run: bool = False, force: bool = False) -> int:
    from .update import rollback
    return rollback(target, backup_id=backup_id, dry_run=dry_run, force=force)


def main():
    parser = argparse.ArgumentParser(prog='python -m toolkit.cli')
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('install')
    p.add_argument('profile', choices=['research'])
    p.add_argument('--target', required=True, type=Path)
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--release', default=None)
    p.add_argument('--sha256', default=None)
    s = sub.add_parser('status')
    s.add_argument('--target', required=True, type=Path)
    b = sub.add_parser('bootstrap')
    b.add_argument('profile', choices=['research'])
    b.add_argument('--target', required=True, type=Path)
    b.add_argument('--dry-run', action='store_true')
    b.add_argument('--install-fonts', action='store_true')
    b.add_argument('--cache-dir', type=Path, default=None)
    b.add_argument('--release', default=None)
    b.add_argument('--sha256', default=None)
    u = sub.add_parser('update')
    u.add_argument('profile', choices=['research'])
    u.add_argument('--target', required=True, type=Path)
    u.add_argument('--dry-run', action='store_true')
    u.add_argument('--resolve', choices=['abort', 'keep', 'overwrite'], default='abort')
    u.add_argument('--release', default=None)
    u.add_argument('--sha256', default=None)
    pk = sub.add_parser('package')
    pk.add_argument('profile', choices=['research'])
    pk.add_argument('--output', type=Path, default=Path('dist'))
    pk.add_argument('--dry-run', action='store_true')
    r = sub.add_parser('rollback')
    r.add_argument('--target', required=True, type=Path)
    r.add_argument('--backup', default=None)
    r.add_argument('--dry-run', action='store_true')
    r.add_argument('--force', action='store_true')
    args = parser.parse_args()
    try:
        if args.command == 'install':
            root = _resolve_root(args.profile, args.release, None, args.sha256)
            return install(args.profile, args.target, args.dry_run, root=root)
        if args.command == 'bootstrap':
            return bootstrap_profile(
                args.profile, args.target, args.dry_run, args.install_fonts, args.cache_dir,
                release=args.release, sha256=args.sha256,
            )
        if args.command == 'update':
            return update_profile(
                args.profile, args.target, args.dry_run, args.resolve,
                release=args.release, sha256=args.sha256,
            )
        if args.command == 'package':
            return package_profile(args.profile, args.output, args.dry_run)
        if args.command == 'rollback':
            return rollback_target(args.target, args.backup, args.dry_run, args.force)
        print(json.dumps(read_state(args.target.expanduser().resolve()), indent=2, ensure_ascii=False))
        return 0
    except (ValueError, OSError, KeyError, yaml.YAMLError) as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1

if __name__ == '__main__':
    sys.exit(main())
