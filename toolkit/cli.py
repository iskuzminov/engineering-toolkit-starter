"""Safe, deterministic Research Toolkit installer (MVP)."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import yaml

ROOT = Path(__file__).resolve().parents[1]
STATE_PATH = Path('.toolkit/state.json')

def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def relative_path(value: str) -> Path:
    p = Path(value)
    if p.is_absolute() or not p.parts or '..' in p.parts or any(part == '.' for part in p.parts):
        raise ValueError(f'Unsafe relative path: {value}')
    return p

def load_manifest(profile: str) -> dict:
    if profile != 'research':
        raise ValueError('MVP supports only research')
    path = ROOT / 'toolkits' / profile / 'manifest.yaml'
    manifest = yaml.safe_load(path.read_text(encoding='utf-8'))
    if manifest.get('schemaVersion') != '1' or manifest['toolkit']['id'] != profile:
        raise ValueError('Unsupported manifest')
    return manifest

def read_state(target: Path) -> dict:
    p = target / STATE_PATH
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding='utf-8'))

def plan(profile: str, target: Path):
    manifest = load_manifest(profile)
    state = read_state(target)
    if state and state.get('toolkit', {}).get('id') != profile:
        raise ValueError('Different toolkit is already installed here')
    actions = []
    for entry in manifest['install']['managed']:
        src_rel, dst_rel = relative_path(entry['source']), relative_path(entry['target'])
        src = ROOT / src_rel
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
    return manifest, state, actions, dirs

def install(profile: str, target: Path, dry_run: bool):
    target = target.expanduser().resolve()
    if target == ROOT or ROOT in target.parents or target in ROOT.parents:
        raise ValueError('Target must be independent from toolkit source')
    manifest, oldstate, actions, dirs = plan(profile, target)
    for action, _, _, name, _ in actions:
        print(f'{action:9} {name}')
    for d in dirs:
        print(f'ensure-dir {d.as_posix()}')
    if any(a[0] == 'conflict' for a in actions):
        print('Conflicts detected. No files were written.', file=sys.stderr)
        return 2
    if dry_run:
        print('Dry run: no changes made')
        return 0
    target.mkdir(parents=True, exist_ok=True)
    for d in dirs:
        (target / d).mkdir(parents=True, exist_ok=True)
    tracked = dict(oldstate.get('files', {}))
    for action, src, dst, name, newhash in actions:
        if action in ('create', 'replace'):
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(src.read_bytes())
        tracked[name] = newhash
    state = {'schemaVersion': '1', 'toolkit': {'id': profile, 'version': manifest['toolkit']['version']}, 'files': tracked}
    path = target / STATE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print('Installation complete')
    return 0

def main():
    parser = argparse.ArgumentParser(prog='python -m toolkit.cli')
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('install')
    p.add_argument('profile', choices=['research'])
    p.add_argument('--target', required=True, type=Path)
    p.add_argument('--dry-run', action='store_true')
    s = sub.add_parser('status')
    s.add_argument('--target', required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'install':
            return install(args.profile, args.target, args.dry_run)
        print(json.dumps(read_state(args.target.expanduser().resolve()), indent=2, ensure_ascii=False))
        return 0
    except (ValueError, OSError, KeyError, yaml.YAMLError) as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1

if __name__ == '__main__':
    sys.exit(main())
