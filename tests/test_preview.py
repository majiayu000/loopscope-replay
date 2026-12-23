"""The distributable example and the combined replay need the same privacy boundary."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'plugins' / 'loopscope' / 'skills' / 'loopscope' / 'scripts'
DEMO = ROOT / 'examples' / 'csv-replay-en'


class Preview(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.tmp = Path(work.name)
        self.output = self.tmp / 'output.html'
        self.run_json = DEMO / 'run.json'
        self.article = DEMO / 'article.json'

    def cli(self, tool, *args):
        return subprocess.run([sys.executable, str(SCRIPTS / tool), *map(str, args)],
                              text=True, capture_output=True, env={**os.environ, 'HOME':str(self.tmp), 'CLAUDE_CONFIG_DIR':'', 'CODEX_HOME':''})

    def test_english_replay(self):
        checked = self.cli('check.py', self.run_json, self.article)
        self.assertEqual(checked.returncode, 0, checked.stdout)
        result = self.cli('build.py', self.run_json, self.article, '-o', self.output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.output.read_bytes(), (DEMO / 'index.html').read_bytes())
        self.assertEqual(json.loads(self.article.read_text())['lang'], 'en')
        self.assertTrue(json.loads(self.run_json.read_text())['synthetic'])
        self.assertNotRegex(self.article.read_text() + self.run_json.read_text(), '[一-鿿]')

    def test_reject_sensitive_content_without_echo(self):
        for key in ['article', 'run']:
            for value in ['person@example.invalid', 'Bearer ' + 'demo' * 6, 'C:\\Users\\example\\work']:
                with self.subTest(target=key, pattern=value[:1]):
                    paths = [self.run_json, self.article]
                    idx = 1 if key == 'article' else 0
                    data = json.loads(paths[idx].read_text())
                    data['metadata'] = [{value: 'hidden'}] if idx else [value]
                    paths[idx] = self.tmp / 'sample.json'
                    paths[idx].write_text(json.dumps(data))
                    for result in [self.cli('check.py', *paths), self.cli('build.py', *paths, '-o', self.output)]:
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn('private-looking', result.stderr)
                        self.assertNotIn(value[:6], result.stderr + result.stdout)
                    self.assertFalse(self.output.exists())

    def test_no_partial_value_in_extractor_error_or_session_list(self):
        name = 'testidentity'
        message = name + '@example.invalid'
        session = self.tmp / '.codex/sessions/2026/01/01/rollout-test.jsonl'
        session.parent.mkdir(parents=True)
        contents = (ROOT / 'tests/fixtures/codex.jsonl').read_text()
        session.write_text(contents.replace('Fix the parser', message))
        result = self.cli('extract.py', session, '--no-git-identity', '-o', self.output)
        self.assertIn('possible secret or email', result.stderr)
        self.assertNotIn(name[:6], result.stdout + result.stderr)
        self.assertFalse(self.output.exists())
        listing = self.cli('sessions.py', '--json')
        self.assertEqual(listing.returncode, 0)
        self.assertEqual(json.loads(listing.stdout)[0]['prompt'], '[hidden]')
        self.assertNotIn(name, listing.stdout)
