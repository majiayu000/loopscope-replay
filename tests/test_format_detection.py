"""An explicit format marker can follow recorded events in an exported stream."""
import json
from pathlib import Path
import tempfile
import unittest

from test_pipeline import run


class FormatDetection(unittest.TestCase):
    def export(self, rows):
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "authored.jsonl", Path(tmp) / "run.json"
            src.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            result = run("extract.py", src, "--no-git-identity", "--repo", "/repo", "--home", tmp, "-o", out)
            return result, json.loads(out.read_bytes()) if out.exists() else None

    def test_late_codex_metadata_preserves_the_whole_replay(self):
        stamp = "2026-01-01T00:00:00Z"

        def row(kind, **payload):
            return {"type": kind, "timestamp": stamp, "payload": payload}

        meta = row("session_meta", cwd="/repo", cli_version="fixture")
        events = [row("event_msg", type="task_started", turn_id="one"),
                  row("turn_context", turn_id="one", model="fixture"),
                  row("event_msg", type="user_message", message="Check the draft."),
                  row("response_item", type="message", role="assistant",
                      content=[{"type": "output_text", "text": "Checked."}]),
                  row("token_usage_record", usage={"input_tokens": 6, "cached_input_tokens": 0,
                                                   "output_tokens": 2, "reasoning_output_tokens": 0}),
                  row("event_msg", type="task_complete", turn_id="one")]
        result, expected = self.export([meta, *events])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((expected["agent"], expected["task"], expected["status"]),
                         ("Codex CLI", "Check the draft.", "finished"))
        self.assertEqual(expected["steps"][0]["messages"], ["Checked."])
        for position in (4, 5, len(events)):
            with self.subTest(position=position):
                result, report = self.export([*events[:position], meta, *events[position:]])
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(report["agent"], "Codex CLI")
                self.assertEqual(report, expected)

    def test_nested_codex_marker_does_not_change_claude_identity(self):
        rows = [{"type": "user", "timestamp": "2026-01-01T00:00:00Z",
                 "message": {"content": "Check the draft."}},
                {"type": "assistant", "timestamp": "2026-01-01T00:00:01Z",
                 "message": {"id": "a", "model": "fixture", "stop_reason": "end_turn",
                             "content": [{"type": "text", "text": "Checked."}]}}]
        result, report = self.export([{"annotation": {"type": "session_meta"}}, *rows])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((report["agent"], report["derived"]["steps"]), ("Claude Code", 1))
