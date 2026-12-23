import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import yaml

from toolkit.cli import install, read_state
from toolkit.update import UpdateError, list_backups, rollback, update

REPO = Path(__file__).resolve().parents[1]


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def run(fn, *args, **kwargs):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = fn(*args, **kwargs)
    return code, out.getvalue(), err.getvalue()


def make_fake_root(base: Path, *, version='0.9.0', agents=None, new_file=None, only_agents=False) -> Path:
    root = base / 'toolkit-src'
    manifest = yaml.safe_load((REPO / 'toolkits/research/manifest.yaml').read_text(encoding='utf-8'))
    manifest['toolkit']['version'] = version
    managed = []
    for entry in manifest['install']['managed']:
        if only_agents and entry['target'] != 'AGENTS.md':
            continue
        src = root / entry['source']
        src.parent.mkdir(parents=True, exist_ok=True)
        data = (REPO / entry['source']).read_bytes()
        if entry['target'] == 'AGENTS.md' and agents is not None:
            data = agents.encode('utf-8')
        src.write_bytes(data)
        managed.append(entry)
    if new_file is not None:
        src = root / 'adapters/opencode/research/NEW.md'
        src.parent.mkdir(parents=True, exist_ok=True)
        src.write_bytes(new_file.encode('utf-8'))
        managed.append({'source': 'adapters/opencode/research/NEW.md', 'target': 'NEW.md'})
    manifest['install']['managed'] = managed
    (root / 'toolkits/research').mkdir(parents=True, exist_ok=True)
    (root / 'toolkits/research/manifest.yaml').write_text(
        yaml.safe_dump(manifest, sort_keys=False), encoding='utf-8'
    )
    return root


class UpdateEngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.target = self.base / 'research'
        code, _, err = run(install, 'research', self.target, False)
        self.assertEqual(code, 0, err)
        self.original_agents = (REPO / 'adapters/opencode/research/AGENTS.md').read_bytes()
        self.installed_version = read_state(self.target)['toolkit']['version']

    def test_update_up_to_date(self):
        state_before = (self.target / '.toolkit/state.json').read_bytes()
        code, out, err = run(update, 'research', self.target, root=REPO)
        self.assertEqual(code, 0, err)
        self.assertIn('Already up to date', out)
        self.assertFalse((self.target / '.toolkit/backups').exists())
        self.assertEqual((self.target / '.toolkit/state.json').read_bytes(), state_before)

    def test_update_dry_run_then_apply_with_backup(self):
        root = make_fake_root(self.base, agents='new agents v2\n', new_file='brand new\n')
        state_before = (self.target / '.toolkit/state.json').read_bytes()

        code, out, err = run(update, 'research', self.target, dry_run=True, root=root)
        self.assertEqual(code, 0, err)
        self.assertIn(f'version   {self.installed_version} -> 0.9.0', out)
        self.assertIn('replace   AGENTS.md', out)
        self.assertIn('create    NEW.md', out)
        self.assertIn('Dry run: no changes made', out)
        self.assertFalse((self.target / '.toolkit/backups').exists())
        self.assertFalse((self.target / 'NEW.md').exists())
        self.assertEqual((self.target / 'AGENTS.md').read_bytes(), self.original_agents)
        self.assertEqual((self.target / '.toolkit/state.json').read_bytes(), state_before)

        code, out, err = run(update, 'research', self.target, root=root)
        self.assertEqual(code, 0, err)
        self.assertIn('Update complete; backup ', out)
        self.assertEqual((self.target / 'AGENTS.md').read_bytes(), b'new agents v2\n')
        self.assertEqual((self.target / 'NEW.md').read_bytes(), b'brand new\n')
        state = read_state(self.target)
        self.assertEqual(state['toolkit']['version'], '0.9.0')
        self.assertEqual(state['files']['AGENTS.md'], digest(b'new agents v2\n'))
        self.assertEqual(state['files']['NEW.md'], digest(b'brand new\n'))

        backups = list_backups(self.target)
        self.assertEqual(len(backups), 1)
        backup_dir, meta = backups[0]
        self.assertEqual(meta['fromVersion'], self.installed_version)
        self.assertEqual(meta['toVersion'], '0.9.0')
        self.assertEqual(meta['state'], json.loads(state_before))
        entries = {e['path']: e for e in meta['entries']}
        self.assertTrue(entries['AGENTS.md']['existed'])
        self.assertFalse(entries['NEW.md']['existed'])
        self.assertEqual((backup_dir / 'files/AGENTS.md').read_bytes(), self.original_agents)

    def test_conflict_aborts_without_writes(self):
        self.target.joinpath('AGENTS.md').write_bytes(b'my custom agents\n')
        root = make_fake_root(self.base, agents='new agents v2\n', new_file='brand new\n')
        state_before = (self.target / '.toolkit/state.json').read_bytes()

        code, out, err = run(update, 'research', self.target, root=root)
        self.assertEqual(code, 2)
        self.assertIn('Conflicts detected', err)
        self.assertIn('conflict  AGENTS.md', out)
        self.assertEqual((self.target / 'AGENTS.md').read_text(encoding='utf-8'), 'my custom agents\n')
        self.assertFalse((self.target / 'NEW.md').exists())
        self.assertFalse((self.target / '.toolkit/backups').exists())
        self.assertEqual((self.target / '.toolkit/state.json').read_bytes(), state_before)

    def test_resolve_overwrite_backs_up_user_version(self):
        self.target.joinpath('AGENTS.md').write_bytes(b'my custom agents\n')
        root = make_fake_root(self.base, agents='new agents v2\n')

        code, out, err = run(update, 'research', self.target, resolve='overwrite', root=root)
        self.assertEqual(code, 0, err)
        self.assertEqual((self.target / 'AGENTS.md').read_bytes(), b'new agents v2\n')
        backup_dir, meta = list_backups(self.target)[0]
        self.assertEqual((backup_dir / 'files/AGENTS.md').read_bytes(), b'my custom agents\n')
        self.assertEqual(read_state(self.target)['files']['AGENTS.md'], digest(b'new agents v2\n'))

    def test_resolve_keep_preserves_and_untracks(self):
        self.target.joinpath('AGENTS.md').write_bytes(b'my custom agents\n')
        root = make_fake_root(self.base, agents='new agents v2\n', new_file='brand new\n')

        code, out, err = run(update, 'research', self.target, resolve='keep', root=root)
        self.assertEqual(code, 0, err)
        self.assertIn('keep      AGENTS.md', out)
        self.assertEqual((self.target / 'AGENTS.md').read_text(encoding='utf-8'), 'my custom agents\n')
        self.assertEqual((self.target / 'NEW.md').read_bytes(), b'brand new\n')
        state = read_state(self.target)
        self.assertNotIn('AGENTS.md', state['files'])
        self.assertIn('NEW.md', state['files'])

        code, out, err = run(update, 'research', self.target, root=root)
        self.assertEqual(code, 2)
        self.assertIn('conflict  AGENTS.md', out)

    def test_rollback_restores_files_and_state(self):
        root = make_fake_root(self.base, agents='new agents v2\n', new_file='brand new\n')
        state_before = (self.target / '.toolkit/state.json').read_bytes()
        self.assertEqual(run(update, 'research', self.target, root=root)[0], 0)

        code, out, err = run(rollback, self.target)
        self.assertEqual(code, 0, err)
        self.assertIn('Rollback complete', out)
        self.assertEqual((self.target / 'AGENTS.md').read_bytes(), self.original_agents)
        self.assertFalse((self.target / 'NEW.md').exists())
        self.assertEqual((self.target / '.toolkit/state.json').read_bytes(), state_before)
        _, meta = list_backups(self.target)[0]
        self.assertIn('rolledBackAt', meta)

        with self.assertRaises(UpdateError):
            rollback(self.target)

    def test_rollback_requires_force_after_later_edits(self):
        root = make_fake_root(self.base, agents='new agents v2\n', new_file='brand new\n')
        self.assertEqual(run(update, 'research', self.target, root=root)[0], 0)
        self.target.joinpath('AGENTS.md').write_bytes(b'edited after update\n')

        with self.assertRaises(UpdateError):
            rollback(self.target)
        self.assertEqual((self.target / 'AGENTS.md').read_bytes(), b'edited after update\n')
        self.assertTrue((self.target / 'NEW.md').exists())

        code, out, err = run(rollback, self.target, force=True)
        self.assertEqual(code, 0, err)
        self.assertEqual((self.target / 'AGENTS.md').read_bytes(), self.original_agents)
        self.assertFalse((self.target / 'NEW.md').exists())

    def test_rollback_dry_run(self):
        root = make_fake_root(self.base, agents='new agents v2\n', new_file='brand new\n')
        self.assertEqual(run(update, 'research', self.target, root=root)[0], 0)
        state_after = (self.target / '.toolkit/state.json').read_bytes()

        code, out, err = run(rollback, self.target, dry_run=True)
        self.assertEqual(code, 0, err)
        self.assertIn('Dry run: no changes made', out)
        self.assertIn('restore   AGENTS.md', out)
        self.assertIn('remove    NEW.md', out)
        self.assertTrue((self.target / 'NEW.md').exists())
        self.assertEqual((self.target / 'AGENTS.md').read_bytes(), b'new agents v2\n')
        self.assertEqual((self.target / '.toolkit/state.json').read_bytes(), state_after)
        _, meta = list_backups(self.target)[0]
        self.assertNotIn('rolledBackAt', meta)

    def test_orphan_managed_file_is_left_in_place_and_untracked(self):
        root = make_fake_root(self.base, agents='new agents v2\n', only_agents=True)
        code, out, err = run(update, 'research', self.target, root=root)
        self.assertEqual(code, 0, err)
        self.assertIn('orphan    .opencode/commands/study.md', out)
        self.assertTrue((self.target / '.opencode/commands/study.md').is_file())
        state = read_state(self.target)
        self.assertEqual(list(state['files']), ['AGENTS.md'])

    def test_rollback_rejects_tampered_backup(self):
        root = make_fake_root(self.base, agents='new agents v2\n')
        self.assertEqual(run(update, 'research', self.target, root=root)[0], 0)
        backup_dir, _ = list_backups(self.target)[0]
        (backup_dir / 'files/AGENTS.md').write_bytes(b'tampered\n')
        with self.assertRaises(UpdateError):
            rollback(self.target)
        self.assertEqual((self.target / 'AGENTS.md').read_bytes(), b'new agents v2\n')

    def test_update_requires_installed_workspace(self):
        with self.assertRaises(UpdateError):
            update('research', self.base / 'not-installed')


if __name__ == '__main__':
    unittest.main()
