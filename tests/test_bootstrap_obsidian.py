import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import yaml

from toolkit.cli import install, read_state
from toolkit.obsidian import BootstrapError, bootstrap, detect_environment, ensure_asset

REPO = Path(__file__).resolve().parents[1]
FONT_REL = 'toolkits/research/assets/fonts/golos-text/GolosText[wght].ttf'
OFL_REL = 'toolkits/research/assets/fonts/golos-text/OFL.txt'


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ObsidianBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.target = self.base / 'research'
        self.cache = self.base / 'cache'
        self.cache.mkdir()
        self.empty_fonts = self.base / 'installed-fonts'
        self.empty_fonts.mkdir()
        self.theme_bytes = b'theme bytes v1\n'
        self.plugin_bytes = b'plugin bytes v1\n'
        self.theme_sha = digest(self.theme_bytes)
        self.plugin_sha = digest(self.plugin_bytes)
        (self.cache / self.theme_sha).write_bytes(self.theme_bytes)
        (self.cache / self.plugin_sha).write_bytes(self.plugin_bytes)
        self.config_path = self.write_config()
        self.install_target()

    def write_config(self, font_sha=None) -> Path:
        font_file = REPO / FONT_REL
        ofl_file = REPO / OFL_REL
        config = {
            'schemaVersion': '1',
            'preset': 'test-preset',
            'vault': 'workspace',
            'appearance': {
                'cssTheme': 'Minimal',
                'interfaceFontFamily': 'Golos Text',
            },
            'snippets': [
                {'name': 'test-headings', 'css': 'body { color: red; }\n'},
            ],
            'theme': {
                'name': 'Minimal',
                'version': '1',
                'files': [{
                    'path': 'workspace/.obsidian/themes/Minimal/theme.css',
                    'url': 'https://example.invalid/theme.css',
                    'sha256': self.theme_sha,
                }],
            },
            'plugins': [{
                'id': 'test-plugin',
                'files': [{
                    'path': 'workspace/.obsidian/plugins/test-plugin/main.js',
                    'url': 'https://example.invalid/main.js',
                    'sha256': self.plugin_sha,
                }],
            }],
            'fonts': [{
                'id': 'golos-text',
                'family': 'Golos Text',
                'filename': 'GolosText[wght].ttf',
                'match_prefix': 'golostext',
                'files': [
                    {
                        'path': '.toolkit/fonts/golos-text/GolosText[wght].ttf',
                        'file': FONT_REL,
                        'sha256': digest(font_file.read_bytes()) if font_sha is None else font_sha,
                    },
                    {
                        'path': '.toolkit/fonts/golos-text/OFL.txt',
                        'file': OFL_REL,
                        'sha256': digest(ofl_file.read_bytes()),
                    },
                ],
            }],
        }
        path = self.base / 'obsidian.yaml'
        path.write_text(yaml.safe_dump(config, sort_keys=False), encoding='utf-8')
        return path

    def install_target(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(install('research', self.target, False), 0)

    def run_bootstrap(self, **kwargs):
        kwargs.setdefault('font_dirs', [self.empty_fonts])
        kwargs.setdefault('obsidian_candidates', [])
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = bootstrap(
                'research',
                self.target,
                cache_dir=self.cache,
                config_path=self.config_path,
                **kwargs,
            )
        return code, out.getvalue(), err.getvalue()

    def test_clean_bootstrap_and_repeat(self):
        note = self.target / 'workspace' / 'Research' / 'existing.md'
        note.write_text('my knowledge', encoding='utf-8')
        self.assertFalse((self.target / 'workspace' / '.obsidian').exists())

        code, out, err = self.run_bootstrap()
        self.assertEqual(code, 0, err)
        self.assertIn('Environment:', out)
        self.assertIn('font-missing', out)
        self.assertIn('Bootstrap complete', out)

        appearance = json.loads((self.target / 'workspace/.obsidian/appearance.json').read_text(encoding='utf-8'))
        self.assertEqual(appearance['cssTheme'], 'Minimal')
        self.assertEqual(appearance['interfaceFontFamily'], 'Golos Text')
        self.assertEqual(appearance['enabledCssSnippets'], ['test-headings'])
        self.assertEqual(
            json.loads((self.target / 'workspace/.obsidian/community-plugins.json').read_text(encoding='utf-8')),
            ['test-plugin'],
        )
        self.assertEqual((self.target / 'workspace/.obsidian/themes/Minimal/theme.css').read_bytes(), self.theme_bytes)
        self.assertEqual((self.target / 'workspace/.obsidian/plugins/test-plugin/main.js').read_bytes(), self.plugin_bytes)
        self.assertEqual((self.target / 'workspace/.obsidian/snippets/test-headings.css').read_text(encoding='utf-8'), 'body { color: red; }\n')
        self.assertEqual((self.target / '.toolkit/fonts/golos-text/GolosText[wght].ttf').read_bytes(), (REPO / FONT_REL).read_bytes())
        self.assertTrue((self.target / '.toolkit/fonts/golos-text/OFL.txt').is_file())
        self.assertEqual(note.read_text(encoding='utf-8'), 'my knowledge')

        state = read_state(self.target)
        self.assertEqual(state['obsidian']['preset'], 'test-preset')
        self.assertIn('workspace/.obsidian/themes/Minimal/theme.css', state['obsidian']['files'])
        self.assertIn('workspace/.obsidian/appearance.json', state['obsidian']['config'])
        state_before = (self.target / '.toolkit/state.json').read_bytes()

        code2, out2, err2 = self.run_bootstrap()
        self.assertEqual(code2, 0, err2)
        self.assertNotIn('create', out2)
        self.assertIn('unchanged', out2)
        self.assertEqual((self.target / '.toolkit/state.json').read_bytes(), state_before)
        self.assertEqual(note.read_text(encoding='utf-8'), 'my knowledge')

    def test_preserves_existing_unrelated_settings_and_plugins(self):
        obsidian = self.target / 'workspace' / '.obsidian'
        obsidian.mkdir()
        (obsidian / 'appearance.json').write_text(json.dumps({
            'baseFontSize': 18,
            'enabledCssSnippets': ['user-snippet'],
        }), encoding='utf-8')
        (obsidian / 'community-plugins.json').write_text(json.dumps(['user-plugin']), encoding='utf-8')

        code, out, err = self.run_bootstrap()
        self.assertEqual(code, 0, err)
        appearance = json.loads((obsidian / 'appearance.json').read_text(encoding='utf-8'))
        self.assertEqual(appearance['baseFontSize'], 18)
        self.assertEqual(appearance['cssTheme'], 'Minimal')
        self.assertEqual(appearance['enabledCssSnippets'], ['user-snippet', 'test-headings'])
        plugins = json.loads((obsidian / 'community-plugins.json').read_text(encoding='utf-8'))
        self.assertEqual(plugins, ['user-plugin', 'test-plugin'])
        self.assertIn('update', out)

    def test_dry_run_makes_no_writes_or_state_changes(self):
        state_before = (self.target / '.toolkit/state.json').read_bytes()
        empty_cache = self.base / 'empty-cache'
        empty_cache.mkdir()
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = bootstrap(
                'research', self.target, dry_run=True,
                cache_dir=empty_cache, config_path=self.config_path,
                font_dirs=[self.empty_fonts], obsidian_candidates=[],
            )
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn('Dry run: no changes made', out.getvalue())
        self.assertIn('download', out.getvalue())
        self.assertFalse((self.target / 'workspace/.obsidian').exists())
        self.assertFalse((self.target / '.toolkit/fonts').exists())
        self.assertEqual((self.target / '.toolkit/state.json').read_bytes(), state_before)

    def test_existing_conflicting_setting_aborts_without_writes(self):
        obsidian = self.target / 'workspace' / '.obsidian'
        obsidian.mkdir()
        appearance_path = obsidian / 'appearance.json'
        appearance_path.write_text(json.dumps({'cssTheme': 'Other'}), encoding='utf-8')
        state_before = (self.target / '.toolkit/state.json').read_bytes()

        code, out, err = self.run_bootstrap()
        self.assertEqual(code, 2)
        self.assertIn('Conflicts detected', err)
        self.assertEqual(json.loads(appearance_path.read_text(encoding='utf-8')), {'cssTheme': 'Other'})
        self.assertFalse((obsidian / 'themes').exists())
        self.assertFalse((self.target / '.toolkit/fonts').exists())
        self.assertEqual((self.target / '.toolkit/state.json').read_bytes(), state_before)

    def test_user_edited_asset_is_preserved_as_conflict(self):
        code, _, err = self.run_bootstrap()
        self.assertEqual(code, 0, err)
        theme_path = self.target / 'workspace/.obsidian/themes/Minimal/theme.css'
        theme_path.write_text('user edit', encoding='utf-8')
        state_before = (self.target / '.toolkit/state.json').read_bytes()

        code, out, err = self.run_bootstrap()
        self.assertEqual(code, 2)
        self.assertIn('Conflicts detected', err)
        self.assertEqual(theme_path.read_text(encoding='utf-8'), 'user edit')
        self.assertEqual((self.target / '.toolkit/state.json').read_bytes(), state_before)

    def test_removed_managed_plugin_is_preserved_as_conflict(self):
        code, _, err = self.run_bootstrap()
        self.assertEqual(code, 0, err)
        plugins_path = self.target / 'workspace/.obsidian/community-plugins.json'
        plugins_path.write_text('[]\n', encoding='utf-8')
        state_before = (self.target / '.toolkit/state.json').read_bytes()

        code, out, err = self.run_bootstrap()
        self.assertEqual(code, 2)
        self.assertIn('removed by user', out)
        self.assertEqual(plugins_path.read_text(encoding='utf-8'), '[]\n')
        self.assertEqual((self.target / '.toolkit/state.json').read_bytes(), state_before)

    def test_checksum_verification_and_cache(self):
        src = self.base / 'asset.bin'
        src.write_bytes(b'asset content')
        expected = digest(b'asset content')
        cache = self.base / 'asset-cache'
        entry = {'url': src.as_uri(), 'sha256': expected}
        self.assertEqual(ensure_asset(entry, cache), b'asset content')
        src.unlink()
        self.assertEqual(ensure_asset(entry, cache), b'asset content')
        (cache / expected).write_bytes(b'tampered')
        with self.assertRaises(BootstrapError):
            ensure_asset(entry, cache)

        (self.cache / self.theme_sha).write_bytes(b'corrupt')
        state_before = (self.target / '.toolkit/state.json').read_bytes()
        with self.assertRaises(BootstrapError):
            self.run_bootstrap()
        self.assertFalse((self.target / 'workspace/.obsidian').exists())
        self.assertEqual((self.target / '.toolkit/state.json').read_bytes(), state_before)

    def test_vendored_font_checksum_mismatch_is_rejected(self):
        self.config_path = self.write_config(font_sha='0' * 64)
        with self.assertRaises(BootstrapError):
            self.run_bootstrap()
        self.assertFalse((self.target / 'workspace/.obsidian').exists())

    def test_install_fonts_option(self):
        fonts_dir = self.base / 'user-fonts'
        fonts_dir.mkdir()
        fonts_dir.rmdir()
        code, out, err = self.run_bootstrap(
            install_fonts=True, font_dirs=[self.empty_fonts], install_font_dir=fonts_dir,
        )
        self.assertEqual(code, 0, err)
        self.assertIn('font-install', out)
        installed = fonts_dir / 'GolosText[wght].ttf'
        self.assertEqual(installed.read_bytes(), (REPO / FONT_REL).read_bytes())

        code2, out2, err2 = self.run_bootstrap(
            install_fonts=False, font_dirs=[fonts_dir], install_font_dir=fonts_dir,
        )
        self.assertEqual(code2, 0, err2)
        self.assertIn('font-ok', out2)
        self.assertNotIn('font-install', out2)

    def test_environment_detection(self):
        obsidian_exe = self.base / 'obsidian.exe'
        obsidian_exe.write_bytes(b'')
        env = detect_environment(self.target, self.target / 'workspace', [obsidian_exe])
        self.assertEqual(env['obsidian'], str(obsidian_exe))
        self.assertEqual(env['vault'], 'existing')
        self.assertFalse(env['vault_has_obsidian_config'])
        (self.target / 'workspace' / '.obsidian').mkdir()
        env = detect_environment(self.target, self.target / 'workspace', [self.base / 'missing'])
        self.assertIsNone(env['obsidian'])
        self.assertTrue(env['vault_has_obsidian_config'])

    def test_bootstrap_requires_installed_workspace(self):
        with self.assertRaises(BootstrapError):
            bootstrap(
                'research', self.base / 'not-installed',
                cache_dir=self.cache, config_path=self.config_path,
                font_dirs=[self.empty_fonts], obsidian_candidates=[],
            )


if __name__ == '__main__':
    unittest.main()
