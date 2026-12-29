"""The picker and replay agree on which recorded user messages are requests."""
import json
from pathlib import Path
import tempfile
import sys
import unittest

from test_codex_turn_prompts import prompt, row, usage
from test_pipeline import run, SCRIPTS

sys.path.insert(0, str(SCRIPTS))
from sessions import codex


class CodexInjectedPrompt(unittest.TestCase):
    def replay_and_picker(self, *events):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            root = home / ".codex/sessions/2026/01/01"
            root.mkdir(parents=True)
            source, output = root / "rollout-example.jsonl", home / "run.json"
            source.write_text("\n".join(map(json.dumps, [
                row("session_meta"), *events, usage("a"),
                row("event_msg", type="task_complete"),
            ])), encoding="utf-8")
            picker = codex(source)
            result = run("extract.py", source, "--home", home, "--no-git-identity", "-o", output)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(output.read_text(encoding="utf-8"))
            return picker["prompt"], report["derived"]["turns"][0]["prompt"]

    def test_injected_modern_messages_do_not_hide_legacy_request(self):
        for injected in ("# AGENTS.md\nExample build instructions", "  <environment_context>example</environment_context>"):
            with self.subTest(injected=injected):
                self.assertEqual(self.replay_and_picker(prompt(injected), prompt("Check the parser", False)),
                                 ("Check the parser", "Check the parser"))

    def test_injected_legacy_messages_are_not_picker_requests(self):
        self.assertEqual(self.replay_and_picker(prompt("# AGENTS.md\nExample build instructions", False),
                                                prompt("Check the parser")),
                         ("Check the parser", "Check the parser"))

    def test_real_modern_request_keeps_legacy_duplicate_suppressed(self):
        self.assertEqual(self.replay_and_picker(prompt("Check the parser"), prompt("Check the parser", False)),
                         ("Check the parser", "Check the parser"))

    def test_only_event_envelopes_can_supply_the_picker_prompt(self):
        for kind in ("session_meta", "turn_context", "response_item"):
            for modern in (False, True):
                with self.subTest(kind=kind, modern=modern):
                    lookalike = {**prompt("Not a request", modern), "type": kind}
                    self.assertEqual(self.replay_and_picker(lookalike, prompt("Actual request")),
                                     ("Actual request", "Actual request"))
