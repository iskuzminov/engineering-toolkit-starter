import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from toolkit.cli import install, package_profile, read_state, update_profile
from toolkit.cli import bootstrap_profile
from toolkit.release import ReleaseError, resolve_source

REPO = Path(__file__).resolve().parents[1]


def run(fn, *args, **kwargs):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = fn(*args, **kwargs)
    return code, out.getvalue(), err.getvalue()


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.target = self.base / 'target'
        self.cache = self.base / 'cache'

    def tearDown(self):
        self._tmp.cleanup()

    def package(self, name='dist'):
        output = self.base / name
        code, out, err = run(package_profile, 'research', output)
        self.assertEqual(code, 0, err)
        return output, out

    def test_package_is_deterministic_and_self_contained(self):
        out1, _ = self.package('dist1')
        out2, _ = self.package('dist2')
        zip1 = out1 / 'research-v0.5.0.zip'
        zip2 = out2 / 'research-v0.5.0.zip'
        self.assertEqual(zip1.read_bytes(), zip2.read_bytes())
        sha1 = hashlib.sha256(zip1.read_bytes()).hexdigest()
        sidecar = (out1 / 'research-v0.5.0.zip.sha256').read_text(encoding='utf-8')
        self.assertEqual(sidecar, f'{sha1}  research-v0.5.0.zip\n')

        with zipfile.ZipFile(zip1) as archive:
            names = set(archive.namelist())
            meta = json.loads(archive.read('release.json'))
            self.assertEqual(meta['profile'], 'research')
            self.assertEqual(meta['version'], '0.5.0')
            for rel, expected in meta['files'].items():
                self.assertIn(rel, names)
                self.assertEqual(hashlib.sha256(archive.read(rel)).hexdigest(), expected)
        for required in (
            'toolkits/research/manifest.yaml',
            'toolkits/research/config/obsidian.yaml',
            'toolkits/research/skills/technical-research/SKILL.md',
            'toolkits/research/skills/research-workflow/SKILL.md',
            'toolkits/research/skills/research-workflow/templates/Interests.md',
            'toolkits/research/skills/research-workflow/templates/Book.md',
            'toolkits/research/skills/research-workflow/templates/Research.md',
            'adapters/opencode/research/AGENTS.md',
            'adapters/opencode/research/.opencode/commands/triage.md',
            'toolkits/research/assets/fonts/golos-text/GolosText[wght].ttf',
            'toolkits/research/assets/fonts/source-serif-4/OFL.txt',
        ):
            self.assertIn(required, names)
        self.assertFalse(any(name.startswith('.git') for name in names))

    def test_package_dry_run_writes_nothing(self):
        output = self.base / 'dist'
        code, out, err = run(package_profile, 'research', output, True)
        self.assertEqual(code, 0, err)
        self.assertIn('Dry run: no files were written', out)
        self.assertIn('toolkits/research/manifest.yaml', out)
        self.assertFalse(output.exists())

    def test_install_from_local_release_matches_repo_install(self):
        output, _ = self.package()
        archive = output / 'research-v0.5.0.zip'
        root = resolve_source(str(archive), 'research', cache_dir=self.cache)
        self.assertTrue((root / 'release.json').is_file())

        code, _, err = run(install, 'research', self.target, False, root=root)
        self.assertEqual(code, 0, err)
        state = read_state(self.target)
        self.assertEqual(state['toolkit']['version'], '0.5.0')
        self.assertEqual(
            (self.target / 'AGENTS.md').read_bytes(),
            (REPO / 'adapters/opencode/research/AGENTS.md').read_bytes(),
        )

        repo_target = self.base / 'repo-target'
        run(install, 'research', repo_target, False)
        self.assertEqual(read_state(repo_target)['files'], state['files'])

        code, out, err = run(
            update_profile, 'research', self.target, False, 'abort', release=str(archive)
        )
        self.assertEqual(code, 0, err)
        self.assertIn('Already up to date', out)

    def test_bootstrap_dry_run_uses_release_root(self):
        output, _ = self.package()
        archive = output / 'research-v0.5.0.zip'
        root = resolve_source(str(archive), 'research', cache_dir=self.cache)
        run(install, 'research', self.target, False, root=root)
        code, out, err = run(
            bootstrap_profile, 'research', self.target, True,
            False, self.cache, release=str(archive),
        )
        self.assertEqual(code, 0, err)
        self.assertIn('Dry run: no changes made', out)
        self.assertFalse((self.target / 'workspace' / '.obsidian').exists())

    def test_resolve_rejects_bad_checksum_and_missing_archive(self):
        output, _ = self.package()
        archive = output / 'research-v0.5.0.zip'
        with self.assertRaises(ReleaseError):
            resolve_source(str(archive), 'research', cache_dir=self.cache, sha256='0' * 64)
        with self.assertRaises(ReleaseError):
            resolve_source(str(self.base / 'missing.zip'), 'research', cache_dir=self.cache)

    def test_extract_rejects_unsafe_entries(self):
        for index, name in enumerate(('../evil.txt', '/abs.txt', 'a\\b.txt')):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, 'w') as archive:
                archive.writestr(name, b'bad')
            bad = self.base / f'bad-{index}.zip'
            bad.write_bytes(buf.getvalue())
            with self.assertRaises(ReleaseError):
                resolve_source(str(bad), 'research', cache_dir=self.cache)
        self.assertFalse((self.base / 'evil.txt').exists())

    def test_tampered_cached_release_is_rejected(self):
        output, _ = self.package()
        archive = output / 'research-v0.5.0.zip'
        root = resolve_source(str(archive), 'research', cache_dir=self.cache)
        manifest = root / 'toolkits/research/manifest.yaml'
        manifest.write_bytes(manifest.read_bytes() + b'\n# tampered\n')
        with self.assertRaises(ReleaseError):
            resolve_source(str(archive), 'research', cache_dir=self.cache)


if __name__ == '__main__':
    unittest.main()
