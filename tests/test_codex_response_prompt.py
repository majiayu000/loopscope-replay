"""The picker can describe Codex exports with only response-item user text."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_codex_turn_prompts import prompt, row, start, usage
from test_pipeline import SCRIPTS, extract


def message(role, *parts):
    return row("response_item", type="message", role=role, content=list(parts))


class CodexResponsePrompt(unittest.TestCase):
    def select(self, *messages):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            log = home / "sessions/2026/01/01/rollout-example.jsonl"
            log.parent.mkdir(parents=True)
            rows = [row("session_meta"), start("a"), *messages, usage("a")]
            log.write_text("".join(json.dumps(record) + "\n" for record in rows), encoding="utf-8")
            proc = subprocess.run([sys.executable, SCRIPTS / "sessions.py", "--agent", "codex", "--json"],
                                  env={**os.environ, "HOME": tmp, "CODEX_HOME": tmp},
                                  capture_output=True, text=True, check=True)
            selected, = json.loads(proc.stdout)
            result, report, _ = extract(log, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            return selected["prompt"], report["task"]

    def test_response_only_picker_matches_the_exported_task(self):
        self.assertEqual(self.select(
            message("developer", {"text": "Project instructions"}),
            message("user", {"text": "File context:\n<INSTRUCTIONS>Use these conventions"}),
            message("user", {"type": "input_image"}, {"text": "  "}),
            message("user", {"text": "Review "}, {"type": "input_image"}, {"text": "the chart"}),
            message("user", {"text": "A later request"}),
        ), ("Review the chart", "Review the chart"))

    def test_explicit_event_prompt_keeps_precedence(self):
        self.assertEqual(self.select(message("user", {"text": "Response copy"}), prompt("Actual request")),
                         ("Actual request", "Actual request"))
