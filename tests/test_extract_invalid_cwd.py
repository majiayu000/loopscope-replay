"""Replay extraction recovers a usable recorded directory without explicit --repo."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import run


class ExtractInvalidCwd(unittest.TestCase):
    def replay(self, agent, bad, valid, override=False):
        root = '/tmp/replay-project'
        if agent == 'claude':
            rows = [
                {'type': 'user', 'cwd': bad, 'timestamp': '2026-01-01T00:00:00Z',
                 'message': {'content': 'Review file'}},
                {'type': 'assistant', 'cwd': root if valid else '', 'timestamp': '2026-01-01T00:00:01Z',
                 'message': {'id': 'a', 'model': 'claude-sonnet-4-5', 'usage': {'input_tokens': 4, 'output_tokens': 5},
                             'content': [{'type': 'tool_use', 'id': 'c', 'name': 'Read', 'input': {'file_path': root + '/sample.txt'}}]}},
                {'type': 'user', 'timestamp': '2026-01-01T00:00:02Z', 'message': {'content': [
                    {'type': 'tool_result', 'tool_use_id': 'c', 'content': 'synthetic preview'}]}}
            ]
        else:
            rows = [
                {'type':'session_meta','timestamp':'2026-01-01T00:00:00Z','payload':{'cwd':root if valid else bad}},
                {'type':'turn_context','timestamp':'2026-01-01T00:00:01Z','payload':{'cwd':bad}},
                {'type':'event_msg','timestamp':'2026-01-01T00:00:02Z','payload':{'type':'user_message','message': 'Review ' + root + '/sample.txt'}}
            ]
        with tempfile.TemporaryDirectory() as tmp:
            source, out = Path(tmp)/'demo.jsonl', Path(tmp)/'run.json'
            source.write_text('\n'.join(map(json.dumps, rows)), encoding='utf-8')
            args = ['--repo', root] if override else []
            res = run('extract.py', source, '--home', '/Users/alice', '--no-git-identity', *args, '-o', out)
            if res.returncode != 0:
                return ('error', res.returncode)
            data = json.loads(out.read_text())
            if agent == 'claude':
                command = data['steps'][0]['calls'][0]['commands'][0]
                return (command['output'], command['output_chars'])
            return data['task']

    def test_invalid_recorded_cwd_is_not_a_directory(self):
        for bad in (True, 42, {'cwd': 'x'}, ['x'], '\t ', '/tmp/bad\0path', '/tmp/bad\ud800'):
            for agent in ('claude', 'codex'):
                for valid in (False, True):
                    with self.subTest(agent=agent, bad=bad, fallback=valid):
                        expected = ('synthetic preview' if valid else None, 17) if agent == 'claude' else (
                            'Review /repo/sample.txt' if valid else 'Review /tmp/replay-project/sample.txt')
                        self.assertEqual(self.replay(agent, bad, valid), expected)
            with self.subTest(override=bad):
                self.assertEqual(self.replay('claude', bad, False, override=True), ('synthetic preview', 17))

    def test_codex_recovers_only_opening_turn_directories(self):
        root = '/tmp/replay-project'
        other = '/tmp/other-project'
        message = 'Review ' + root + '/sample.txt'

        def event(kind, **payload):
            return {'type': kind, 'timestamp': '2026-01-01T00:00:00Z', 'payload': payload}

        prompt = event('event_msg', type='user_message', message=message)
        started = event('event_msg', type='task_started')
        later = event('turn_context', cwd=root)
        empty_turn = {'type': 'turn_context', 'timestamp': '2026-01-01T00:00:00Z'}
        cases = [
            ('opening fallback', None, ' ', [later, prompt], None, 'Review /repo/sample.txt'),
            ('empty turn envelope', None, ' ', [empty_turn, later, prompt], None, 'Review /repo/sample.txt'),
            ('after prompt', None, ' ', [prompt, later], None, message),
            ('after task start', None, ' ', [started, later, prompt], None, message),
            ('known session', other, ' ', [later, prompt], None, message),
            ('known first turn', None, other, [later, prompt], None, message),
            ('explicit repo', None, ' ', [later, prompt], other, message),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            source, out = Path(tmp) / 'session.jsonl', Path(tmp) / 'run.json'
            for label, session_cwd, turn_cwd, tail, override, expected in cases:
                with self.subTest(case=label):
                    rows = [event('session_meta', cwd=session_cwd), event('turn_context', cwd=turn_cwd), *tail]
                    source.write_text('\n'.join(map(json.dumps, rows)), encoding='utf-8')
                    args = ['--repo', override] if override else []
                    result = run('extract.py', source, '--home', '/Users/alice', '--no-git-identity', *args, '-o', out)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(out.read_text())['task'], expected)
