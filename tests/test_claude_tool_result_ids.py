"""Only identifiable Claude tool results can establish a command's outcome."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import extract


class ClaudeToolResultIdentity(unittest.TestCase):
    def replay(self, call_ids, result_ids):
        # Omit identifiers by passing {}; keep null distinct from an absent field.
        calls = [{"type": "tool_use", "name": "Bash", "input": {"command": f"test {i}"}, **fields}
                 for i, fields in enumerate(call_ids)]
        results = [{"type": "tool_result", "content": f"result {i}", "is_error": i == 0, **fields}
                   for i, fields in enumerate(result_ids)]
        rows = [
            {"type": "user", "timestamp": "2026-01-01T00:00:00Z", "message": {"content": "Check the build"}},
            {"type": "assistant", "timestamp": "2026-01-01T00:00:01Z", "message": {
                "id": "reply", "model": "claude-sonnet-4-5", "usage": {"input_tokens": 4, "output_tokens": 2},
                "content": calls}},
            {"type": "user", "timestamp": "2026-01-01T00:00:02Z", "message": {"content": results}},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "claude.jsonl"
            source.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            result, data, _ = extract(source, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
        return [(cmd["exit_code"], cmd["output"], cmd["output_chars"])
                for call in data["steps"][0]["calls"] for cmd in call["commands"]]

    def test_anonymous_calls_do_not_share_one_result(self):
        for fields in ({}, {"id": None}, {"id": ""}, {"id": "   "}, {"id": 7}, {"id": True}):
            result_fields = {"tool_use_id": fields["id"]} if "id" in fields else {}
            with self.subTest(fields=fields):
                self.assertEqual(self.replay([fields, {"id": "ok"}, fields, {"id": "bad"}],
                                             [{"tool_use_id": "bad"}, result_fields, {"tool_use_id": "ok"}]),
                                 [(None, "", 0), (0, "result 2", 8), (None, "", 0), (1, "result 0", 8)])

    def test_container_ids_are_ignored_on_either_side(self):
        for bad in ([], {}):
            with self.subTest(bad=bad):
                self.assertEqual(self.replay([{"id": bad}, {"id": "known"}], [{"tool_use_id": "known"}]),
                                 [(None, "", 0), (1, "result 0", 8)])
                self.assertEqual(self.replay([{"id": "known"}], [{"tool_use_id": bad}, {"tool_use_id": "known"}]),
                                 [(0, "result 1", 8)])

    def test_ids_are_compared_exactly(self):
        self.assertEqual(self.replay([{"id": "first"}, {"id": " first "}, {"id": "unknown"}],
                                     [{"tool_use_id": " first "}, {"tool_use_id": "first"}]),
                         [(0, "result 1", 8), (1, "result 0", 8), (None, "", 0)])

    def test_reused_invocation_id_cannot_share_a_receipt(self):
        self.assertEqual(self.replay([{"id": "shared"}, {"id": "shared"}, {"id": "ok"}],
                                     [{"tool_use_id": "shared"}, {"tool_use_id": "ok"}]),
                         [(None, "", 0), (None, "", 0), (0, "result 1", 8)])

    def test_conflicting_receipts_do_not_replace_a_failure_with_success(self):
        self.assertEqual(self.replay([{"id": "shared"}, {"id": "ok"}],
                                     [{"tool_use_id": "shared"}, {"tool_use_id": "shared"},
                                      {"tool_use_id": "ok"}]),
                         [(None, "", 0), (0, "result 2", 8)])

    def test_identical_repeated_receipt_preserves_confirmed_outcome(self):
        duplicate = {"tool_use_id": "known", "content": "stable output", "is_error": True}
        self.assertEqual(self.replay([{"id": "known"}], [duplicate, duplicate]),
                         [(1, "stable output", 13)])
