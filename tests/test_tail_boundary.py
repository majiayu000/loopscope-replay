"""Keep complete boundary records in the bounded session status scan."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"
sys.path.insert(0, str(SCRIPTS))
from sessions import tail_lines


class TailBoundary(unittest.TestCase):
    def test_aligned_completion_at_default_window_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".codex/sessions/2026/12/17/rollout-authored.jsonl"
            path.parent.mkdir(parents=True)
            end = b'{"type":"event_msg","payload":{"type":"task_complete"}}\n'
            extra = b'{"type":"note","text":"' + b'x' * (120000 - len(end) - 26) + b'"}\n'
            tail = end + extra
            self.assertEqual(len(tail), 120000)
            path.write_bytes(b'{"type":"event_msg","payload":{"type":"task_started"}}\n' + tail)
            os.utime(path, (1, 1))
            p = subprocess.run(
                [sys.executable, SCRIPTS / "sessions.py", "--agent", "codex", "--json"],
                env={**os.environ, "HOME": tmp, "CODEX_HOME": ""}, capture_output=True, text=True, check=True,
            )
            self.assertEqual(json.loads(p.stdout)[0]["status"], "finished")

    def test_partial_row_is_ignored_and_whole_file_is_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tail.jsonl"
            path.write_bytes(b'{"first":1}\r\n{"second":2}')
            self.assertEqual(tail_lines(path, len(b'{"second":2}')), [{"second": 2}])
            self.assertEqual(tail_lines(path, len(b'{"second":2}') - 1), [])
            self.assertEqual(tail_lines(path), [{"first": 1}, {"second": 2}])

    def test_carriage_return_inside_json_is_not_a_record_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tail.jsonl"
            path.write_bytes(b'{"first":1}\r\n{"second":\r 2}\r\n')
            self.assertEqual(tail_lines(path), [{"first": 1}, {"second": 2}],
                             "tail scan dropped a record with JSON carriage-return whitespace")
