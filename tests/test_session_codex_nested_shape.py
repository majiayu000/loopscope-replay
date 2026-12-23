"""Unexpected nested record shapes must not stop the Codex session picker."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts/sessions.py"


class CodexNestedShape(unittest.TestCase):
    def test_cli_skips_non_object_payloads_and_non_text_content(self):
        with tempfile.TemporaryDirectory() as home:
            root = Path(home) / ".codex/sessions/2026/12/19"
            root.mkdir(parents=True)
            for label, head, tail in [
                ("damaged", [
                    {"type": "session_meta", "payload": ["unrecognized"]},
                    {"type": "event_msg", "payload": "unrecognized"},
                    {"type": "event_msg", "payload": {"type": "item_completed", "item": [1]}},
                    {"type": "event_msg", "payload": {"type": "item_completed", "item": {
                        "type": "UserMessage", "content": [{"text": 7}, {"text": "damaged"}],
                    }}},
                ], [{"type": "event_msg", "payload": [1]}]),
                ("fallback", [
                    {"type": "event_msg", "payload": {"type": "item_completed", "item": {
                        "type": "UserMessage", "content": [{"text": 7}, {"text": ""}],
                    }}},
                    {"type": "event_msg", "payload": {"type": "user_message", "message": "fallback"}},
                    {"type": "event_msg", "payload": {"type": "user_message", "message": "later"}},
                ], []),
                ("blank", [
                    {"type": "event_msg", "payload": {"type": "item_completed", "item": {
                        "type": "UserMessage", "content": [{"text": "  "}, {"text": "\t"}],
                    }}},
                    {"type": "event_msg", "payload": {"type": "user_message", "message": "\n "}},
                    {"type": "event_msg", "payload": {"type": "user_message", "message": "  real request  "}},
                ], []),
                ("control", [
                    {"type": "event_msg", "payload": {"type": "user_message", "message": "control"}},
                ], []),
            ]:
                events = [*head, {"type": "event_msg", "payload": {"type": "task_complete"}}, *tail]
                (root / f"rollout-{label}.jsonl").write_text(
                    "".join(json.dumps(event) + "\n" for event in events), encoding="utf-8",
                )
            out = subprocess.run(
                [sys.executable, SCRIPT, "--agent", "codex", "--json"],
                env={**os.environ, "HOME": home, "CODEX_HOME": ""}, capture_output=True, text=True,
            )
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertEqual(
                {row["prompt"]: row["status"] for row in json.loads(out.stdout)},
                {"damaged": "finished", "control": "finished", "fallback": "finished", "real request": "finished"},
            )

    def test_codex_start_prefers_text_metadata_then_first_timestamp(self):
        with tempfile.TemporaryDirectory() as home:
            root = Path(home) / ".codex/sessions/2026/12/20"
            root.mkdir(parents=True)
            first = "2026-12-20T08:00:00Z"
            explicit = "2026-12-20T07:59:59Z"
            for label, meta in [("fallback", {"display": explicit}), ("explicit", explicit)]:
                events = [
                    {"type": "session_meta", "payload": {"timestamp": meta}},
                    {"type": "event_msg", "timestamp": first, "payload": {"type": "task_started"}},
                    {"type": "event_msg", "payload": {"type": "user_message", "message": label}},
                ]
                (root / f"rollout-{label}.jsonl").write_text(
                    "".join(json.dumps(event) + "\n" for event in events), encoding="utf-8",
                )
            out = subprocess.run(
                [sys.executable, SCRIPT, "--agent", "codex", "--json"],
                env={**os.environ, "HOME": home, "CODEX_HOME": ""}, capture_output=True, text=True,
            )
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertEqual({row["prompt"]: row["started"] for row in json.loads(out.stdout)},
                             {"fallback": first, "explicit": explicit})
