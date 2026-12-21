"""Blank metadata should not mask a usable replay start time."""
import json
import sys
from pathlib import Path
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] /
                      "plugins/loopscope/skills/loopscope/scripts"))
from sessions import claude, codex


class SessionBlankStart(unittest.TestCase):
    def test_blank_timestamp_falls_back_in_both_adapters(self):
        timestamp = "2026-12-21T08:00:00Z"
        with tempfile.TemporaryDirectory() as d:
            for adapter, rows in (
                (codex, [
                    {"type": "session_meta", "timestamp": "\t ", "payload": {"timestamp": "  "}},
                    {"type": "event_msg", "timestamp": timestamp,
                     "payload": {"type": "user_message", "message": "start"}},
                ]),
                (claude, [
                    {"type": "user", "timestamp": "\t ", "message": {"content": "start"}},
                    {"type": "assistant", "timestamp": timestamp},
                ]),
            ):
                with self.subTest(adapter=adapter.__name__):
                    path = Path(d) / "example.jsonl"
                    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
                    self.assertEqual(adapter(path)["started"], timestamp)
