"""Failed Claude file actions must not be counted as completed changes."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import extract


class FailedClaudeEdits(unittest.TestCase):
    def replay(self, name, failed):
        target = {"notebook_path" if name == "NotebookEdit" else "file_path": "/Users/alice/proj/file.txt"}
        if name == "Write":
            target["content"] = "one\ntwo"
        rows = [
            {"type": "user", "cwd": "/Users/alice/proj", "timestamp": "2026-01-01T00:00:00Z",
             "message": {"role": "user", "content": "Update the file"}},
            {"type": "assistant", "timestamp": "2026-01-01T00:00:01Z",
             "message": {"id": "a", "model": "claude-opus-5-5", "content": [
                 {"type": "tool_use", "id": "call", "name": name, "input": target}
             ], "usage": {"input_tokens": 12, "output_tokens": 5}}},
            {"type": "user", "timestamp": "2026-01-01T00:00:02Z",
             "message": {"role": "user", "content": [
                 {"type": "tool_result", "tool_use_id": "call", "content": "denied" if failed else "ok",
                  "is_error": failed}
             ]}, "toolUseResult": {} if name == "Write" else
             {"structuredPatch": [{"lines": ["-old", "+new"]}]}},
        ]
        if failed is None:
            rows.pop()  # Interrupted replay: tool request recorded, but no result.
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp) / "claude.jsonl"
            session.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            result, data, _ = extract(session, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            return data

    def test_failed_actions_are_not_edits(self):
        for name in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
            with self.subTest(name=name):
                data = self.replay(name, True)
                counts = data["derived"]
                call = data["steps"][0]["calls"][0]
                self.assertEqual((counts["files_edited"], counts["lines_added"], counts["lines_removed"]), (0, 0, 0))
                self.assertEqual(call["tool"], name)
                self.assertEqual(call["edits"], [])
                self.assertEqual(call["other"], [{"type": name + " (failed)"}])

    def test_successful_actions_retain_actual_edits(self):
        for name in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
            with self.subTest(name=name):
                data = self.replay(name, False)
                counts = data["derived"]
                expected = (1, 2, 0) if name == "Write" else (1, 1, 1)
                self.assertEqual((counts["files_edited"], counts["lines_added"], counts["lines_removed"]), expected)
                self.assertEqual(data["steps"][0]["calls"][0]["other"], [])

    def test_unconfirmed_actions_are_not_completed_edits(self):
        for name in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
            with self.subTest(name=name):
                data = self.replay(name, None)
                counts = data["derived"]
                call = data["steps"][0]["calls"][0]
                self.assertEqual((counts["files_edited"], counts["lines_added"], counts["lines_removed"]), (0, 0, 0))
                self.assertEqual(call["tool"], name)
                self.assertEqual(call["edits"], [])
                self.assertEqual(call["other"], [{"type": name + " (unconfirmed)"}])
