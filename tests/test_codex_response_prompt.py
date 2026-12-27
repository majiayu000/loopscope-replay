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

    def test_file_context_events_do_not_replace_the_users_request(self):
        setup = "File context:\n<INSTRUCTIONS>Use the fixture conventions</INSTRUCTIONS>"
        for modern in (False, True):
            with self.subTest(modern=modern):
                self.assertEqual(self.select(prompt(setup, modern), prompt("Review the chart", False)),
                                 ("Review the chart", "Review the chart"))
                self.assertEqual(self.select(prompt(setup, modern)), ("", None))

    def test_real_prompt_events_can_discuss_instruction_tags(self):
        for text in ("Explain what <INSTRUCTIONS> means.",
                     "File context: explain this <INSTRUCTIONS> tag in the docs."):
            with self.subTest(text=text):
                self.assertEqual(self.select(prompt(text)), (text, text))
