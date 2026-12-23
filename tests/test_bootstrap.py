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
            self.assertTrue((target / 'workspace/Tools').is_dir())
            self.assertTrue((target / 'workspace/Sources').is_dir())
            self.assertTrue((target / 'workspace/Attachments/Books').is_dir())
            self.assertTrue((target / 'workspace/Interests.md').is_file())
            self.assertTrue((target / 'workspace/Inbox.md').is_file())
            self.assertFalse((target / 'workspace/.obsidian').exists())
            state = json.loads((target / '.toolkit/state.json').read_text(encoding='utf-8'))
            self.assertNotIn('workspace/Interests.md', state['files'])
            self.assertNotIn('workspace/Inbox.md', state['files'])
            for name in ('Article.md', 'Book.md', 'Tool.md', 'Research.md', 'Source.md'):
                self.assertTrue(
                    (target / '.agents/skills/research-workflow/templates' / name).is_file()
                )
            first = (target / '.toolkit/state.json').read_bytes()
            self.assertEqual(install('research', target, False), 0)
            self.assertEqual(first, (target / '.toolkit/state.json').read_bytes())

    def test_seed_files_are_user_content(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / 'research'
            self.assertEqual(install('research', target, False), 0)
            interests = target / 'workspace/Interests.md'
            original = interests.read_text(encoding='utf-8')
            self.assertIn('Распределённые системы', original)
            interests.write_text('my interests', encoding='utf-8')
            self.assertEqual(install('research', target, False), 0)
            self.assertEqual(interests.read_text(encoding='utf-8'), 'my interests')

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
