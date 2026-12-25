"""Ignore JSON values that are not event objects before format detection."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import FIX, run


class ExtractRecordShape(unittest.TestCase):
    def test_non_events_do_not_change_valid_replays(self):
        ignored = [None, True, 3, -0.4, 'type', [], [{'type': 'session_meta'}]]
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / 'fixture.jsonl', Path(tmp) / 'run.json'
            for fixture in ('codex.jsonl', 'claude.jsonl'):
                rows = [json.loads(line) for line in (FIX / fixture).read_text().splitlines() if line.strip()]
                def export(records):
                    src.write_text('\n'.join(map(json.dumps, records)) + '\n', encoding='utf-8')
                    result = run('extract.py', src, '--repo', '/Users/alice/proj', '--home', '/Users/alice',
                                 '--no-git-identity', '--redact', 'Alice Example', '-o', out)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    return out.read_bytes()
                baseline = export(rows)
                for noise in (ignored, [{}], [{'note': 'synthetic annotation'}], [{}] * 5):
                    for position in (0, 1, 4, len(rows)):
                        with self.subTest(fixture=fixture, position=position, noise=noise):
                            self.assertEqual(export(rows[:position] + noise + rows[position:]), baseline)
