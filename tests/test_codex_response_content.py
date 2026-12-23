"""Codex response-item content may include image-only or other non-text parts."""
import unittest
import tempfile
import json
from pathlib import Path
from test_pipeline import extract
from test_codex_turn_prompts import row, start, usage


class CodexResponseContent(unittest.TestCase):
    def replay(self, *items):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "session.jsonl"
            source.write_text("\n".join(map(json.dumps, [
                row("session_meta"), start("a"), *items, usage("a"),
            ])), encoding="utf-8")
            result, data, _ = extract(source, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            return data

    @staticmethod
    def message(role, content):
        return row("response_item", type="message", role=role, content=content)

    def test_mixed_response_content_keeps_text(self):
        data = self.replay(
            self.message("developer", [{"text": "Example instructions"}, {"text": None}]),
            self.message("user", [{"text": "Review "}, {"type": "input_image", "text": None},
                                  {"text": "the chart"}]),
            self.message("assistant", [{"text": "The chart"}, {"text": 3}, {"text": " is ready."}]),
        )
        self.assertEqual(data["task"], "Review the chart")
        self.assertEqual(data["steps"][0]["messages"], ["The chart is ready."])

    def test_image_only_user_does_not_hide_later_text_request(self):
        data = self.replay(
            self.message("user", [{"type": "input_image"}]),
            self.message("user", [{"text": "Summarize the chart"}]),
        )
        self.assertEqual(data["task"], "Summarize the chart")

    def test_list_tool_output_with_nontext_parts_preserves_token_count(self):
        data = self.replay(
            row("response_item", type="function_call", name="exec_command", call_id="a"),
            row("response_item", type="function_call_output", call_id="a",
                output=[{"text": None}, {"text": "original token count: 49"}, {"text": 3}]),
        )
        self.assertEqual(data["steps"][0]["calls"][0]["truncated_from_tokens"], 49)
