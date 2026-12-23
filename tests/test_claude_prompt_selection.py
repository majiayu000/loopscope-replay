"""The Claude picker should describe the same request as the offline replay."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_pipeline import SCRIPTS


class ClaudePromptSelection(unittest.TestCase):
    def select(self, prefix):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / ".claude/projects/demo/example.jsonl"
            log.parent.mkdir(parents=True)
            rows = [{"type": "user", "cwd": tmp, "timestamp": "2026-01-01T00:00:00Z", **prefix},
                    {"type": "user", "timestamp": "2026-01-01T00:00:01Z",
                     "message": {"content": [{"type": "text", "text": "Review the report"}]}},
                    {"type": "assistant", "timestamp": "2026-01-01T00:00:02Z",
                     "message": {"id": "demo", "content": [], "stop_reason": "end_turn"}}]
            log.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")

            def invoke(script, *args):
                proc = subprocess.run([sys.executable, SCRIPTS / script, *args], capture_output=True,
                                      env={**os.environ, "HOME": tmp, "CLAUDE_CONFIG_DIR": ""})
                self.assertEqual(proc.returncode, 0, proc.stderr)
                return proc.stdout

            selected, = json.loads(invoke("sessions.py", "--json", "--agent", "claude"))
            out = Path(tmp) / "run.json"
            invoke("extract.py", log, "--no-git-identity", "-o", out)
            return selected["prompt"], json.loads(out.read_bytes())["task"]

    def test_internal_rows_are_not_the_request(self):
        for prefix in [
            {"isCompactSummary": True, "message": {"content": "Earlier conversation summary"}},
            {"message": {"content": "[Request interrupted by user]"}},
            {"message": {"content": [{"type": "tool_result", "content": "ok"},
                                     {"type": "text", "text": "Tool notice"}]}},
        ]:
            with self.subTest(prefix=prefix):
                self.assertEqual(self.select(prefix), ("Review the report", "Review the report"))

    def test_real_first_request_is_preserved(self):
        self.assertEqual(self.select({"message": {"content": "Start here"}}), ("Start here", "Start here"))

    def test_nontext_export_fragment_keeps_real_request_text(self):
        first = {"message": {"content": [
            {"type": "text", "text": None},
            {"type": "text", "text": "Review the summary"},
            {"type": "text", "text": "and include totals"},
        ]}}
        self.assertEqual(self.select(first), ("Review the summary and include totals",
                                              "Review the summary\nand include totals"))
