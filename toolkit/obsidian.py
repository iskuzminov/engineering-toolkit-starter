"""Research Bootstrap v0.2: configure an installed workspace as an Obsidian Vault.

The bootstrap is additive and deterministic:
- asset bytes are content-addressed and verified by SHA-256 before use;
- existing user files/settings are compared before any write;
- user-modified managed files or differing preset settings are reported as
  conflicts and nothing is written when conflicts exist.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import urllib.request
from typing import Optional
import yaml

from .common import ROOT, STATE_PATH, digest, read_state, write_state


class BootstrapError(ValueError):
    """Raised for invalid bootstrap configuration, assets or targets."""


@dataclass
class DesiredFile:
    rel: str
    sha256: str
    content: Optional[bytes]
    url: Optional[str]


def relative_path(value: str) -> Path:
    p = Path(value)
    if p.is_absolute() or not p.parts or '..' in p.parts or any(part == '.' for part in p.parts):
        raise BootstrapError(f'Unsafe relative path: {value}')
    return p


def safe_destination(target: Path, rel: str) -> Path:
    rel_path = relative_path(rel)
    cur = target
    for part in rel_path.parts:
        cur = cur / part
        if cur.is_symlink():
            raise BootstrapError(f'Symlink in destination: {rel}')
    return cur


def load_obsidian_config(profile: str, config_path: Optional[Path] = None, root: Optional[Path] = None) -> dict:
    base = Path(root).expanduser().resolve() if root is not None else ROOT
    path = config_path or (base / 'toolkits' / profile / 'config' / 'obsidian.yaml')
    if not path.is_file():
        raise BootstrapError(f'Obsidian config not found: {path}')
    config = yaml.safe_load(path.read_text(encoding='utf-8'))
    if not isinstance(config, dict) or config.get('schemaVersion') != '1':
        raise BootstrapError('Unsupported Obsidian config')
    if not config.get('vault'):
        raise BootstrapError('Obsidian config is missing vault')
    relative_path(config['vault'])
    return config


def default_cache_dir() -> Path:
    override = os.environ.get('TOOLKIT_CACHE_DIR')
    if override:
        return Path(override).expanduser()
    home = Path.home()
    system = platform.system()
    if system == 'Windows':
        base = Path(os.environ.get('LOCALAPPDATA') or home / 'AppData' / 'Local')
        return base / 'engineering-toolkit' / 'cache'
    if system == 'Darwin':
        return home / 'Library' / 'Caches' / 'engineering-toolkit'
    base = Path(os.environ.get('XDG_CACHE_HOME') or home / '.cache')
    return base / 'engineering-toolkit'


def ensure_asset(entry: dict, cache_dir: Path) -> bytes:
    """Return verified bytes for a pinned asset, downloading into the cache if needed."""
    expected = entry.get('sha256')
    if not isinstance(expected, str) or len(expected) != 64:
        raise BootstrapError(f'Invalid sha256 in asset: {entry!r}')
    cache_dir = Path(cache_dir)
    cached = cache_dir / expected
    if cached.exists():
        if not cached.is_file():
            raise BootstrapError(f'Cached asset is not a file: {cached}')
        data = cached.read_bytes()
        if digest(data) != expected:
            raise BootstrapError(f'Cached asset checksum mismatch: {cached}')
        return data
    url = entry.get('url')
    if not url:
        raise BootstrapError(f'Asset has no URL: {entry!r}')
    request = urllib.request.Request(url, headers={'User-Agent': 'engineering-toolkit/0.2'})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            data = response.read()
    except (OSError, ValueError) as exc:
        raise BootstrapError(f'Failed to download {url}: {exc}') from exc
    actual = digest(data)
    if actual != expected:
        raise BootstrapError(f'Checksum mismatch for {url}: expected {expected}, got {actual}')
    cache_dir.mkdir(parents=True, exist_ok=True)
    tmp = cache_dir / f'.{expected}.tmp'
    tmp.write_bytes(data)
    tmp.replace(cached)
    return data


def cache_status(entry: dict, cache_dir: Path) -> str:
    expected = entry['sha256']
    cached = Path(cache_dir) / expected
    if cached.exists():
        if not cached.is_file() or digest(cached.read_bytes()) != expected:
            raise BootstrapError(f'Cached asset checksum mismatch: {cached}')
        return 'cached'
    return 'download'


def _obsidian_candidates() -> list[Path]:
    home = Path.home()
    system = platform.system()
    paths: list[Path] = []
    override = os.environ.get('OBSIDIAN_PATH')
    if override:
        paths.append(Path(override).expanduser())
    which = shutil.which('Obsidian.exe') or shutil.which('obsidian')
    if which:
        paths.append(Path(which))
    if system == 'Windows':
        local = Path(os.environ.get('LOCALAPPDATA') or home / 'AppData' / 'Local')
        program_files = Path(os.environ.get('PROGRAMFILES') or r'C:\Program Files')
        program_files_x86 = Path(os.environ.get('PROGRAMFILES(X86)') or r'C:\Program Files (x86)')
        paths.extend([
            local / 'Programs' / 'Obsidian' / 'Obsidian.exe',
            local / 'Obsidian' / 'Obsidian.exe',
            program_files / 'Obsidian' / 'Obsidian.exe',
            program_files_x86 / 'Obsidian' / 'Obsidian.exe',
        ])
    elif system == 'Darwin':
        paths.extend([
            Path('/Applications/Obsidian.app'),
            home / 'Applications' / 'Obsidian.app',
        ])
    else:
        paths.extend([
            home / '.local' / 'bin' / 'obsidian',
            Path('/usr/bin/obsidian'),
            Path('/snap/bin/obsidian'),
            Path('/var/lib/flatpak/exports/bin/md.obsidian.Obsidian'),
            home / '.local' / 'share' / 'flatpak' / 'exports' / 'bin' / 'md.obsidian.Obsidian',
        ])
    return paths


def find_obsidian(candidates: Optional[list[Path]] = None) -> Optional[Path]:
    for path in (candidates if candidates is not None else _obsidian_candidates()):
        try:
            if path.exists():
                return path
        except OSError:
            continue
    return None


def detect_environment(target: Path, vault_dir: Path, obsidian_candidates: Optional[list[Path]] = None) -> dict:
    found = find_obsidian(obsidian_candidates)
    return {
        'os': f'{platform.system()} {platform.release()}'.strip(),
        'obsidian': str(found) if found else None,
        'vault': 'existing' if vault_dir.is_dir() else 'new',
        'vault_has_obsidian_config': (vault_dir / '.obsidian').is_dir(),
    }


def default_font_dirs() -> list[Path]:
    home = Path.home()
    system = platform.system()
    if system == 'Windows':
        local = Path(os.environ.get('LOCALAPPDATA') or home / 'AppData' / 'Local')
        windir = Path(os.environ.get('WINDIR') or r'C:\Windows')
        return [local / 'Microsoft' / 'Windows' / 'Fonts', windir / 'Fonts']
    if system == 'Darwin':
        return [
            home / 'Library' / 'Fonts',
            Path('/Library/Fonts'),
            Path('/System/Library/Fonts'),
            Path('/System/Library/Fonts/Supplemental'),
        ]
    return [
        home / '.local' / 'share' / 'fonts',
        home / '.fonts',
        Path('/usr/local/share/fonts'),
        Path('/usr/share/fonts'),
    ]


def user_font_dir() -> Path:
    home = Path.home()
    system = platform.system()
    if system == 'Windows':
        local = Path(os.environ.get('LOCALAPPDATA') or home / 'AppData' / 'Local')
        return local / 'Microsoft' / 'Windows' / 'Fonts'
    if system == 'Darwin':
        return home / 'Library' / 'Fonts'
    return home / '.local' / 'share' / 'fonts'


def installed_font_names(font_dirs: list[Path]) -> set[str]:
    names: set[str] = set()
    for directory in font_dirs:
        try:
            if not directory.is_dir():
                continue
            for path in directory.rglob('*'):
                if path.is_file():
                    names.add(path.name.casefold())
        except OSError:
            continue
    return names


def is_font_installed(font: dict, installed_names: set[str]) -> bool:
    filename = str(font.get('filename', '')).casefold()
    prefix = str(font.get('match_prefix', '')).casefold()
    if filename and filename in installed_names:
        return True
    if prefix:
        for name in installed_names:
            if prefix in name and name.endswith(('.ttf', '.otf', '.ttc')):
                return True
    return False


def _register_windows_font(dest: Path, family: str) -> None:
    try:
        import winreg
    except ImportError:
        return
    try:
        key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows NT\CurrentVersion\Fonts')
        try:
            winreg.SetValueEx(key, f'{family} (TrueType)', 0, winreg.REG_SZ, str(dest))
        finally:
            winreg.CloseKey(key)
    except OSError as exc:
        print(f'Warning: could not register font {dest.name}: {exc}', file=sys.stderr)


def install_font_file(src: Path, font: dict, destination_dir: Path, register: bool = True) -> Path:
    destination_dir.mkdir(parents=True, exist_ok=True)
    dest = destination_dir / font['filename']
    data = src.read_bytes()
    if dest.exists():
        if dest.is_file() and dest.read_bytes() == data:
            return dest
        raise BootstrapError(f'Refusing to overwrite existing font file: {dest}')
    tmp = dest.with_name(f'.{dest.name}.tmp')
    tmp.write_bytes(data)
    tmp.replace(dest)
    if register and platform.system() == 'Windows':
        _register_windows_font(dest, font['family'])
    return dest


def _font_ttf_entry(font: dict) -> dict:
    for entry in font.get('files', []):
        if Path(entry['path']).name == font.get('filename'):
            return entry
    raise BootstrapError(f'Font {font.get("id")!r} is missing file for {font.get("filename")!r}')


def _read_vendored_file(value: str, expected_sha: str, root: Optional[Path] = None) -> bytes:
    rel = relative_path(value)
    src = (Path(root).expanduser().resolve() if root is not None else ROOT) / rel
    if src.is_symlink() or not src.is_file():
        raise BootstrapError(f'Vendored asset not found or not a regular file: {value}')
    data = src.read_bytes()
    actual = digest(data)
    if actual != expected_sha:
        raise BootstrapError(f'Vendored asset checksum mismatch for {value}: expected {expected_sha}, got {actual}')
    return data


def _collect_desired(config: dict, root: Optional[Path] = None) -> list[dict]:
    vault_rel = relative_path(config['vault'])
    entries: list[dict] = []
    seen: set[str] = set()

    def add(path: str, sha256: str, *, content: Optional[bytes] = None, url: Optional[str] = None, kind: str = 'asset') -> None:
        rel = relative_path(path).as_posix()
        if rel in seen:
            raise BootstrapError(f'Duplicate managed path in Obsidian config: {rel}')
        seen.add(rel)
        if content is not None:
            actual = digest(content)
            if actual != sha256:
                raise BootstrapError(f'Internal checksum mismatch for {rel}')
        elif not url:
            raise BootstrapError(f'Asset has neither vendored file nor URL: {rel}')
        entries.append({'path': rel, 'sha256': sha256, 'content': content, 'url': url, 'kind': kind})

    def add_file(f: dict, kind: str) -> None:
        content = None
        if f.get('file'):
            content = _read_vendored_file(f['file'], f['sha256'], root=root)
        add(f['path'], f['sha256'], content=content, url=f.get('url'), kind=kind)

    theme = config.get('theme')
    if theme:
        for f in theme.get('files', []):
            add_file(f, 'theme')
    for plugin in config.get('plugins', []):
        for f in plugin.get('files', []):
            add_file(f, 'plugin')
    for font in config.get('fonts', []):
        for f in font.get('files', []):
            add_file(f, 'font')
    for snippet in config.get('snippets', []):
        css = snippet['css']
        content = css.encode('utf-8') if css.endswith('\n') else (css + '\n').encode('utf-8')
        add(f'{vault_rel.as_posix()}/.obsidian/snippets/{snippet["name"]}.css', digest(content), content=content, kind='snippet')
    return entries


def _plan_assets(target: Path, entries: list[dict], old_files: dict, cache_dir: Path, dry_run: bool):
    actions: list[tuple[str, str, str]] = []
    conflicts: list[str] = []
    writes: list[DesiredFile] = []
    desired_hashes: dict[str, str] = {}
    for entry in entries:
        rel = entry['path']
        sha = entry['sha256']
        dest = safe_destination(target, rel)
        if dest.exists() and not dest.is_file():
            op = 'conflict'
            reason = 'destination exists and is not a regular file'
            conflicts.append(f'{rel}: {reason}')
            actions.append(('conflict', rel, reason))
        elif not dest.exists():
            op = 'create'
        else:
            current = digest(dest.read_bytes())
            oldhash = old_files.get(rel)
            if current == sha:
                op = 'unchanged'
            elif oldhash and current == oldhash:
                op = 'replace'
            else:
                op = 'conflict'
                reason = 'local file differs from preset'
                conflicts.append(f'{rel}: {reason}')
                actions.append(('conflict', rel, reason))
        desired_hashes[rel] = sha
        if op == 'create':
            if entry['content'] is None:
                status = cache_status(entry, cache_dir)
                actions.append((status, sha[:12], entry['url'] if status == 'download' else ''))
                writes.append(DesiredFile(rel, sha, None, entry['url']))
            else:
                writes.append(DesiredFile(rel, sha, entry['content'], None))
            actions.append(('create', rel, ''))
        elif op == 'replace':
            if entry['content'] is None:
                status = cache_status(entry, cache_dir)
                actions.append((status, sha[:12], entry['url'] if status == 'download' else ''))
                writes.append(DesiredFile(rel, sha, None, entry['url']))
            else:
                writes.append(DesiredFile(rel, sha, entry['content'], None))
            actions.append(('replace', rel, ''))
        elif op == 'unchanged':
            actions.append(('unchanged', rel, ''))
    return actions, conflicts, writes, desired_hashes


def _json_bytes(value) -> bytes:
    return (json.dumps(value, indent=2, ensure_ascii=False) + '\n').encode('utf-8')


def _read_json_file(path: Path):
    try:
        return json.loads(path.read_text(encoding='utf-8')), None
    except (OSError, json.JSONDecodeError) as exc:
        return None, str(exc)


def _plan_object_config(target: Path, rel: str, values: dict, lists: dict, old_state: dict):
    actions: list[tuple[str, str, str]] = []
    conflicts: list[str] = []
    changes: list[str] = []
    dest = safe_destination(target, rel)
    existed = dest.exists()
    if existed and not dest.is_file():
        reason = 'destination exists and is not a regular file'
        conflicts.append(f'{rel}: {reason}')
        return [('conflict', rel, reason)], conflicts, None, dict(old_state)
    if existed:
        existing, error = _read_json_file(dest)
        if error is not None or not isinstance(existing, dict):
            reason = 'existing file is not a valid JSON object'
            conflicts.append(f'{rel}: {reason}')
            return [('conflict', rel, reason)], conflicts, None, dict(old_state)
    else:
        existing = {}
    out = copy.deepcopy(existing)
    old_keys = old_state.get('keys', {}) if isinstance(old_state.get('keys'), dict) else {}
    managed_keys = dict(old_keys)
    for key, desired in values.items():
        if key in existing:
            current = existing[key]
            if current == desired:
                managed_keys[key] = desired
            elif key in old_keys and current == old_keys[key]:
                out[key] = desired
                managed_keys[key] = desired
                changes.append(f'set {key}={desired!r}')
            else:
                reason = f'setting {key!r} differs from preset'
                conflicts.append(f'{rel}: {reason}')
                actions.append(('conflict', rel, reason))
        else:
            if key in old_keys:
                reason = f'setting {key!r} was removed by user'
                conflicts.append(f'{rel}: {reason}')
                actions.append(('conflict', rel, reason))
            else:
                out[key] = desired
                managed_keys[key] = desired
                changes.append(f'set {key}={desired!r}')
    old_lists = old_state.get('lists', {}) if isinstance(old_state.get('lists'), dict) else {}
    managed_lists: dict[str, set[str]] = {k: set(v) for k, v in old_lists.items() if isinstance(v, list)}
    for key, items in lists.items():
        existed_key = key in existing
        if existed_key:
            current_list = existing[key]
            if not isinstance(current_list, list):
                reason = f'setting {key!r} is not a JSON array'
                conflicts.append(f'{rel}: {reason}')
                actions.append(('conflict', rel, reason))
                continue
            new_list = list(current_list)
        else:
            new_list = []
        old_managed = set(old_lists.get(key, [])) if isinstance(old_lists.get(key), list) else set()
        if not existed_key and old_managed:
            reason = f'setting {key!r} was removed by user'
            conflicts.append(f'{rel}: {reason}')
            actions.append(('conflict', rel, reason))
            continue
        managed = set(old_managed)
        changed_list = False
        for item in items:
            if item in new_list:
                managed.add(item)
            elif item in old_managed:
                reason = f'{key!r} item {item!r} was removed by user'
                conflicts.append(f'{rel}: {reason}')
                actions.append(('conflict', rel, reason))
            else:
                new_list.append(item)
                managed.add(item)
                changed_list = True
                changes.append(f'append {key} {item!r}')
        if changed_list or (not existed_key and new_list):
            out[key] = new_list
            changed_list = True
        managed_lists[key] = managed
    new_state = {
        'type': 'object',
        'keys': managed_keys,
        'lists': {k: sorted(v) for k, v in managed_lists.items()},
    }
    if conflicts:
        return actions, conflicts, None, new_state
    if not existed:
        actions.append(('create', rel, ''))
        return actions, conflicts, _json_bytes(out), new_state
    if changes:
        actions.append(('update', rel, '; '.join(changes)))
        return actions, conflicts, _json_bytes(out), new_state
    actions.append(('unchanged', rel, ''))
    return actions, conflicts, None, new_state


def _plan_array_config(target: Path, rel: str, items: list[str], old_state: dict):
    actions: list[tuple[str, str, str]] = []
    conflicts: list[str] = []
    changes: list[str] = []
    dest = safe_destination(target, rel)
    existed = dest.exists()
    if existed and not dest.is_file():
        reason = 'destination exists and is not a regular file'
        conflicts.append(f'{rel}: {reason}')
        return [('conflict', rel, reason)], conflicts, None, dict(old_state)
    if existed:
        existing, error = _read_json_file(dest)
        if error is not None or not isinstance(existing, list):
            reason = 'existing file is not a valid JSON array'
            conflicts.append(f'{rel}: {reason}')
            return [('conflict', rel, reason)], conflicts, None, dict(old_state)
    else:
        existing = []
    out = list(existing)
    old_managed = set(old_state.get('items', [])) if isinstance(old_state.get('items'), list) else set()
    managed = set(old_managed)
    for item in items:
        if item in out:
            managed.add(item)
        elif item in old_managed:
            reason = f'plugin {item!r} was removed by user'
            conflicts.append(f'{rel}: {reason}')
            actions.append(('conflict', rel, reason))
        else:
            out.append(item)
            managed.add(item)
            changes.append(f'append {item!r}')
    new_state = {'type': 'array', 'items': sorted(managed)}
    if conflicts:
        return actions, conflicts, None, new_state
    if not existed:
        actions.append(('create', rel, ''))
        return actions, conflicts, _json_bytes(out), new_state
    if changes:
        actions.append(('update', rel, '; '.join(changes)))
        return actions, conflicts, _json_bytes(out), new_state
    actions.append(('unchanged', rel, ''))
    return actions, conflicts, None, new_state


def plan_bootstrap(
    target: Path,
    config: dict,
    state: dict,
    cache_dir: Path,
    *,
    install_fonts: bool = False,
    dry_run: bool = False,
    font_dirs: Optional[list[Path]] = None,
    install_font_dir: Optional[Path] = None,
    obsidian_candidates: Optional[list[Path]] = None,
    root: Optional[Path] = None,
):
    vault_rel = relative_path(config['vault'])
    vault_dir = target / vault_rel
    environment = detect_environment(target, vault_dir, obsidian_candidates)
    entries = _collect_desired(config, root=root)
    old_obs = state.get('obsidian', {}) if isinstance(state.get('obsidian'), dict) else {}
    old_files = old_obs.get('files', {}) if isinstance(old_obs.get('files'), dict) else {}

    actions, conflicts, writes, desired_hashes = _plan_assets(target, entries, old_files, cache_dir, dry_run)

    desired_values = dict(config.get('appearance') or {})
    snippet_names = [snippet['name'] for snippet in config.get('snippets', [])]
    desired_lists = {'enabledCssSnippets': snippet_names} if snippet_names else {}
    appearance_rel = f'{vault_rel.as_posix()}/.obsidian/appearance.json'
    plugin_list_rel = f'{vault_rel.as_posix()}/.obsidian/community-plugins.json'

    old_config_state = old_obs.get('config', {}) if isinstance(old_obs.get('config'), dict) else {}
    config_states = dict(old_config_state)

    app_actions, app_conflicts, app_bytes, app_state = _plan_object_config(
        target, appearance_rel, desired_values, desired_lists, old_config_state.get(appearance_rel, {})
    )
    actions.extend(app_actions)
    conflicts.extend(app_conflicts)
    config_states[appearance_rel] = app_state
    if app_bytes is not None:
        writes.append(DesiredFile(appearance_rel, digest(app_bytes), app_bytes, None))

    plugin_ids = [plugin['id'] for plugin in config.get('plugins', [])]
    plug_actions, plug_conflicts, plug_bytes, plug_state = _plan_array_config(
        target, plugin_list_rel, plugin_ids, old_config_state.get(plugin_list_rel, {})
    )
    actions.extend(plug_actions)
    conflicts.extend(plug_conflicts)
    config_states[plugin_list_rel] = plug_state
    if plug_bytes is not None:
        writes.append(DesiredFile(plugin_list_rel, digest(plug_bytes), plug_bytes, None))

    new_files = dict(old_files)
    new_files.update(desired_hashes)
    new_obs = dict(old_obs)
    new_obs.update({
        'schemaVersion': '1',
        'preset': config.get('preset', 'custom'),
        'vault': vault_rel.as_posix(),
        'files': new_files,
        'config': config_states,
    })
    new_state = dict(state)
    new_state['obsidian'] = new_obs
    state_changed = new_state != state

    font_actions, fonts_to_install = _plan_fonts(
        config, font_dirs if font_dirs is not None else default_font_dirs(),
        install_fonts, install_font_dir if install_font_dir is not None else user_font_dir(),
    )
    actions.extend(font_actions)
    if state_changed:
        actions.append(('state', STATE_PATH.as_posix(), 'update'))

    return {
        'environment': environment,
        'actions': actions,
        'conflicts': conflicts,
        'writes': writes,
        'new_state': new_state,
        'state_changed': state_changed,
        'fonts_to_install': fonts_to_install,
        'cache_dir': cache_dir,
        'target': target,
        'install_font_dir': install_font_dir if install_font_dir is not None else user_font_dir(),
        'install_fonts_flag': install_fonts,
    }


def _plan_fonts(config: dict, font_dirs: list[Path], install_fonts: bool, install_font_dir: Path):
    names = installed_font_names(font_dirs)
    actions: list[tuple[str, str, str]] = []
    pending: list[dict] = []
    for font in config.get('fonts', []):
        family = font['family']
        if is_font_installed(font, names):
            actions.append(('font-ok', family, ''))
        elif install_fonts:
            actions.append(('font-install', family, str(install_font_dir / font['filename'])))
            pending.append(font)
        else:
            actions.append(('font-missing', family, 'install manually or use --install-fonts'))
    return actions, pending


def _print_environment(env: dict) -> None:
    if env.get('obsidian'):
        obsidian = f"found ({env['obsidian']})"
    else:
        obsidian = 'not found'
    vault_state = f"{env['vault']} ({'has .obsidian' if env.get('vault_has_obsidian_config') else 'no .obsidian'})"
    print(f"Environment: os={env['os']}; obsidian={obsidian}; vault={vault_state}")


def bootstrap(
    profile: str,
    target: Path,
    dry_run: bool = False,
    install_fonts: bool = False,
    cache_dir: Optional[Path] = None,
    *,
    config_path: Optional[Path] = None,
    root: Optional[Path] = None,
    font_dirs: Optional[list[Path]] = None,
    install_font_dir: Optional[Path] = None,
    obsidian_candidates: Optional[list[Path]] = None,
) -> int:
    target = Path(target).expanduser().resolve()
    state = read_state(target)
    if not state or state.get('toolkit', {}).get('id') != profile:
        raise BootstrapError('Target is not an installed research workspace; run install first')
    config = load_obsidian_config(profile, config_path, root=root)
    cache = Path(cache_dir).expanduser().resolve() if cache_dir is not None else default_cache_dir()
    plan = plan_bootstrap(
        target, config, state, cache,
        install_fonts=install_fonts, dry_run=dry_run,
        font_dirs=font_dirs, install_font_dir=install_font_dir,
        obsidian_candidates=obsidian_candidates, root=root,
    )
    _print_environment(plan['environment'])
    for op, path, detail in plan['actions']:
        suffix = f' {detail}' if detail else ''
        print(f'{op:12} {path}{suffix}')
    if plan['conflicts']:
        print('Conflicts detected. No files were written.', file=sys.stderr)
        return 2
    if dry_run:
        print('Dry run: no changes made')
        return 0

    # Resolve/fetch all required asset bytes before writing anything to the target.
    resolved: list[tuple[str, bytes]] = []
    for write in plan['writes']:
        if write.content is not None:
            data = write.content
        else:
            data = ensure_asset({'url': write.url, 'sha256': write.sha256}, cache)
        if digest(data) != write.sha256:
            raise BootstrapError(f'Checksum mismatch for {write.rel}')
        resolved.append((write.rel, data))

    for rel, data in resolved:
        dest = safe_destination(target, rel)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(f'.{dest.name}.tmp')
        tmp.write_bytes(data)
        tmp.replace(dest)

    if plan['fonts_to_install']:
        user_dir = plan['install_font_dir']
        custom_install_dir = install_font_dir is not None
        for font in plan['fonts_to_install']:
            ttf_rel = relative_path(_font_ttf_entry(font)['path']).as_posix()
            src = target / ttf_rel
            install_font_file(src, font, user_dir, register=not custom_install_dir)
        if platform.system() == 'Linux':
            fc_cache = shutil.which('fc-cache')
            if fc_cache:
                subprocess.run([fc_cache, '-f'], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    if plan['state_changed']:
        write_state(target, plan['new_state'])
    print('Bootstrap complete')
    return 0
