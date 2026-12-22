"""Keep Codex prompt extraction to one pass through the session head."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] /
                      "plugins/loopscope/skills/loopscope/scripts"))
import sessions


class PromptWork(unittest.TestCase):
    def test_codex_checks_each_head_record_once(self):
        records = [{"type": "session_meta", "payload": {"cwd": "/example"}},
                   {"type": "event_msg", "payload": {"type": "user_message", "message": " "}},
                   {"type": "event_msg", "payload": {"type": "user_message", "message": "hello"}},
                   {"type": "event_msg", "payload": {"type": "task_complete"}}]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "session.jsonl"
            path.write_text("".join(json.dumps(x) + "\n" for x in records), encoding="utf-8")
            with patch.object(sessions, "codex_prompt", wraps=sessions.codex_prompt) as scan:
                result = sessions.codex(path)
            self.assertEqual(result["prompt"], "hello")
            self.assertTrue(result["finished"])
            self.assertEqual(scan.call_count, 3, "Codex prompt head scanned twice")
