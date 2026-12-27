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

    def test_malformed_claude_attachment_uses_missing_payload_contract(self):
        rows = [json.loads(line) for line in (FIX / 'claude.jsonl').read_text().splitlines() if line.strip()]
        self.assertEqual(rows[0]['type'], 'attachment')
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / 'fixture.jsonl', Path(tmp) / 'run.json'

            def export(payload):
                changed = [{**rows[0], 'attachment': payload}, *rows[1:]]
                src.write_text('\n'.join(map(json.dumps, changed)) + '\n', encoding='utf-8')
                result = run('extract.py', src, '--repo', '/Users/alice/proj', '--home', '/Users/alice',
                             '--no-git-identity', '--redact', 'Alice Example', '-o', out)
                self.assertEqual(result.returncode, 0, result.stderr)
                return out.read_bytes()

            # Missing/null/empty payloads already render an unknown empty attachment.
            baseline = export(None)
            self.assertEqual(json.loads(baseline)['context'][0], {'label': 'attachment.unknown', 'chars': 2})
            for payload in ({}, [], False, 0, '', ['skill_listing'], 'skill_listing', True, 7, 1.5):
                with self.subTest(payload=payload):
                    self.assertEqual(export(payload), baseline)

            # The original valid payload retains its complete context metadata.
            original = export(rows[0]['attachment'])
            self.assertEqual(json.loads(original)['context'][0],
                             {'label': 'attachment.skill_listing',
                              'chars': len(json.dumps(rows[0]['attachment'], ensure_ascii=False))})
