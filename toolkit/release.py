"""Research Release Pipeline v0.4: portable profile archives.

- ``package`` builds a deterministic, self-contained ZIP for a profile and its
  ``.sha256`` sidecar (sha256sum-compatible);
- the archive mirrors the source layout (``toolkits/<profile>/...`` and
  ``adapters/...``) plus a ``release.json`` manifest with per-file hashes;
- ``resolve_source`` turns a local ZIP, a directory or an HTTPS release URL into
  a verified source root that ``install``, ``bootstrap`` and ``update`` accept.
"""
from __future__ import annotations

import io
import json
from pathlib import Path
import shutil
import urllib.request
import zipfile
from typing import Optional
import yaml

from .common import ROOT, digest


class ReleaseError(ValueError):
    """Raised for invalid release archives, checksums or sources."""


def relative_path(value: str) -> Path:
    p = Path(value)
    if p.is_absolute() or not p.parts or '..' in p.parts or any(part == '.' for part in p.parts):
        raise ReleaseError(f'Unsafe relative path: {value}')
    return p


def _iter_file_refs(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if key == 'file' and isinstance(item, str):
                yield item
            else:
                yield from _iter_file_refs(item)
    elif isinstance(value, list):
        for item in value:
            yield from _iter_file_refs(item)


def collect_release_files(profile: str, root: Optional[Path] = None) -> tuple[dict[str, bytes], dict]:
    source_root = Path(root).expanduser().resolve() if root is not None else ROOT
    manifest_rel = f'toolkits/{profile}/manifest.yaml'
    manifest_path = source_root / relative_path(manifest_rel)
    if not manifest_path.is_file() or manifest_path.is_symlink():
        raise ReleaseError(f'Manifest not found: {manifest_rel}')
    manifest = yaml.safe_load(manifest_path.read_text(encoding='utf-8'))
    toolkit = manifest.get('toolkit') if isinstance(manifest, dict) else None
    version = str(toolkit.get('version', '')).strip() if isinstance(toolkit, dict) else ''
    if (
        not isinstance(manifest, dict)
        or manifest.get('schemaVersion') != '1'
        or not isinstance(toolkit, dict)
        or toolkit.get('id') != profile
        or not version
    ):
        raise ReleaseError('Unsupported manifest')

    files: dict[str, bytes] = {}

    def add(rel: str) -> None:
        path = relative_path(rel)
        posix = path.as_posix()
        if posix in files:
            return
        src = source_root / path
        if src.is_symlink() or not src.is_file():
            raise ReleaseError(f'Missing or unsafe release file: {posix}')
        files[posix] = src.read_bytes()

    add(manifest_rel)
    for entry in manifest.get('install', {}).get('managed', []):
        add(entry['source'])
    for entry in manifest.get('workspace', {}).get('seed', []):
        add(entry['source'])
    config_rel = f'toolkits/{profile}/config/obsidian.yaml'
    config_path = source_root / relative_path(config_rel)
    if config_path.is_file():
        add(config_rel)
        config = yaml.safe_load(config_path.read_text(encoding='utf-8'))
        for ref in _iter_file_refs(config):
            add(ref)
    metadata = {'schemaVersion': '1', 'profile': profile, 'version': version}
    return files, metadata


def build_archive(files: dict[str, bytes], metadata: dict) -> bytes:
    payload = dict(files)
    release_meta = dict(metadata)
    release_meta['files'] = {rel: digest(data) for rel, data in sorted(payload.items())}
    payload['release.json'] = (
        json.dumps(release_meta, indent=2, ensure_ascii=False, sort_keys=True) + '\n'
    ).encode('utf-8')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for rel in sorted(payload):
            info = zipfile.ZipInfo(rel, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, payload[rel])
    return buffer.getvalue()


def package(profile: str, output_dir: Path, dry_run: bool = False, root: Optional[Path] = None) -> int:
    files, metadata = collect_release_files(profile, root)
    archive = build_archive(files, metadata)
    archive_sha = digest(archive)
    archive_name = f'{profile}-v{metadata["version"]}.zip'
    output_dir = Path(output_dir).expanduser().resolve()
    archive_path = output_dir / archive_name
    sidecar_path = output_dir / f'{archive_name}.sha256'
    for rel in sorted(files):
        print(f'include   {rel}')
    print(f'archive   {archive_name} ({len(files)} files)')
    print(f'sha256    {archive_sha}')
    if dry_run:
        print('Dry run: no files were written')
        return 0
    output_dir.mkdir(parents=True, exist_ok=True)
    archive_path.write_bytes(archive)
    sidecar_path.write_bytes(f'{archive_sha}  {archive_name}\n'.encode('utf-8'))
    print('Package complete')
    return 0


def _download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={'User-Agent': 'engineering-toolkit/0.4'})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return response.read()
    except (OSError, ValueError) as exc:
        raise ReleaseError(f'Failed to download {url}: {exc}') from exc


def _fetch_sidecar(url: str) -> str:
    try:
        with urllib.request.urlopen(
            urllib.request.Request(url, headers={'User-Agent': 'engineering-toolkit/0.4'}), timeout=60
        ) as response:
            text = response.read().decode('utf-8')
    except (OSError, ValueError) as exc:
        raise ReleaseError(f'Failed to fetch release checksum {url}: {exc}') from exc
    token = text.strip().split()[0] if text.strip() else ''
    if len(token) != 64 or any(ch not in '0123456789abcdefABCDEF' for ch in token):
        raise ReleaseError(f'Invalid release checksum file: {url}')
    return token.lower()


def _extract_zip(data: bytes, dest: Path) -> None:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ReleaseError(f'Invalid release archive: {exc}') from exc
    with archive:
        for info in archive.infolist():
            name = info.filename
            if '\\' in name or name.startswith('/') or ':' in name:
                raise ReleaseError(f'Unsafe archive entry: {name}')
            rel = relative_path(name)
            if info.is_dir():
                (dest / rel).mkdir(parents=True, exist_ok=True)
                continue
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ReleaseError(f'Symlink in archive: {name}')
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(info))


def verify_release_root(root: Path, profile: str) -> Path:
    meta_path = root / 'release.json'
    manifest_path = root / 'toolkits' / profile / 'manifest.yaml'
    if not meta_path.is_file():
        if not manifest_path.is_file():
            raise ReleaseError(f'Release does not contain profile {profile!r}')
        return root
    try:
        meta = json.loads(meta_path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReleaseError(f'Invalid release.json: {exc}') from exc
    if meta.get('schemaVersion') != '1' or meta.get('profile') != profile:
        raise ReleaseError('Release metadata does not match the requested profile')
    files = meta.get('files')
    if not isinstance(files, dict) or not files:
        raise ReleaseError('Release metadata has no file list')
    for rel, expected in files.items():
        src = root / relative_path(rel)
        if src.is_symlink() or not src.is_file():
            raise ReleaseError(f'Release file missing: {rel}')
        if digest(src.read_bytes()) != expected:
            raise ReleaseError(f'Release file checksum mismatch: {rel}')
    if not manifest_path.is_file():
        raise ReleaseError(f'Release does not contain profile {profile!r}')
    manifest = yaml.safe_load(manifest_path.read_text(encoding='utf-8'))
    if manifest.get('toolkit', {}).get('version') != meta.get('version'):
        raise ReleaseError('Release version does not match manifest version')
    return root


def _extract_cached(data: bytes, sha: str, profile: str, cache_root: Path) -> Path:
    dest = cache_root / sha
    if (dest / '.complete').is_file():
        return verify_release_root(dest, profile)
    dest_tmp = cache_root / f'.{sha}.tmp'
    if dest_tmp.exists():
        shutil.rmtree(dest_tmp)
    dest_tmp.mkdir(parents=True)
    try:
        _extract_zip(data, dest_tmp)
        verify_release_root(dest_tmp, profile)
        if dest.exists():
            shutil.rmtree(dest)
        dest_tmp.replace(dest)
        (dest / '.complete').write_bytes(b'')
    finally:
        if dest_tmp.exists():
            shutil.rmtree(dest_tmp, ignore_errors=True)
    return dest


def resolve_source(
    release: Optional[str],
    profile: str,
    cache_dir: Optional[Path] = None,
    sha256: Optional[str] = None,
) -> Path:
    """Return a verified source root for ``release`` (None means the repo)."""
    if not release:
        return ROOT
    from .obsidian import default_cache_dir

    base_cache = Path(cache_dir).expanduser().resolve() if cache_dir is not None else default_cache_dir()
    cache_root = base_cache / 'releases'
    raw = str(release)
    if raw.startswith('http://') or raw.startswith('https://'):
        expected = sha256.lower() if sha256 is not None else _fetch_sidecar(raw + '.sha256')
        data = _download(raw)
        actual = digest(data)
        if actual != expected:
            raise ReleaseError(f'Release checksum mismatch for {raw}: expected {expected}, got {actual}')
        return _extract_cached(data, actual, profile, cache_root)
    path = Path(release).expanduser()
    if path.is_dir():
        return verify_release_root(path.resolve(), profile)
    if not path.is_file():
        raise ReleaseError(f'Release archive not found: {release}')
    data = path.read_bytes()
    actual = digest(data)
    if sha256 is not None and sha256.lower() != actual:
        raise ReleaseError(f'Release checksum mismatch for {release}: expected {sha256.lower()}, got {actual}')
    return _extract_cached(data, actual, profile, cache_root)
