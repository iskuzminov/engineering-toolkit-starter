import json
from pathlib import Path
import tempfile
import unittest
from toolkit.cli import install

class BootstrapTests(unittest.TestCase):
    def test_install_and_repeat(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / 'research'
            self.assertEqual(install('research', target, False), 0)
            self.assertTrue((target / 'workspace/Books').is_dir())
            self.assertFalse((target / 'workspace/.obsidian').exists())
            first = (target / '.toolkit/state.json').read_bytes()
            self.assertEqual(install('research', target, False), 0)
            self.assertEqual(first, (target / '.toolkit/state.json').read_bytes())
    def test_dry_run(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / 'research'
            self.assertEqual(install('research', target, True), 0)
            self.assertFalse(target.exists())
    def test_user_edit_conflict(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / 'research'
            install('research', target, False)
            p = target / 'AGENTS.md'
            p.write_text('user edits', encoding='utf-8')
            self.assertEqual(install('research', target, False), 2)
            self.assertEqual(p.read_text(encoding='utf-8'), 'user edits')

if __name__ == '__main__':
    unittest.main()
