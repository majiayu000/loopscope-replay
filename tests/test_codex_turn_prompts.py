"""Keep the offline replay's turn labels attached to the recorded request."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import run


def row(kind, **fields):
    return {"type": kind, "payload": fields, "timestamp": "2026-01-01T00:00:00Z"}


def start(turn):
    return row("event_msg", type="task_started", turn_id=turn)


def prompt(text, modern=True):
    if modern:
        return row("event_msg", type="item_completed",
                   item={"type": "UserMessage", "content": [{"text": text}]})
    return row("event_msg", type="user_message", message=text)


def usage(turn):
    return row("token_usage_record", turn_id=turn, usage={
        "input_tokens": 30, "cached_input_tokens": 10,
        "output_tokens": 5, "reasoning_output_tokens": 0,
    })


class CodexTurnPrompts(unittest.TestCase):
    def prompts(self, *rows):
        with tempfile.TemporaryDirectory() as tmp:
            source, out = Path(tmp) / "session.jsonl", Path(tmp) / "run.json"
            source.write_text("\n".join(map(json.dumps, [row("session_meta"), *rows])))
            result = run("extract.py", source, "--no-git-identity", "-o", out)
            self.assertEqual(result.returncode, 0, result.stderr)
            return [turn["prompt"] for turn in json.loads(out.read_text())["derived"]["turns"]]

    def test_aborted_unmeasured_turn_does_not_shift_prompts(self):
        self.assertEqual(self.prompts(
            start("a"), prompt("Interrupted request"),
            row("event_msg", type="turn_aborted", turn_id="a"),
            start("b"), prompt("Actual work"), usage("b"),
            start("c"), prompt("Final work"), usage("c"),
        ), ["Actual work", "Final work"])

    def test_missing_prompt_does_not_borrow_later_request(self):
        self.assertEqual(self.prompts(
            start("a"), prompt("First request"), usage("a"),
            start("b"), usage("b"),
            start("c"), prompt("Third request"), usage("c"),
        ), ["First request", None, "Third request"])

    def test_mixed_legacy_and_modern_envelopes(self):
        self.assertEqual(self.prompts(
            start("a"), prompt("First request", False), prompt("First request"), usage("a"),
            start("b"), prompt("Legacy request", False), usage("b"),
            start("c"), prompt("Third request"), prompt("Third request", False), usage("c"),
        ), ["First request", "Legacy request", "Third request"])

    def test_old_log_without_turn_start_keeps_positional_labels(self):
        self.assertEqual(self.prompts(
            prompt("First request", False), usage("a"),
            prompt("Second request", False), usage("b"),
        ), ["First request", "Second request"])

    def test_older_anonymous_prefix_survives_transition_to_identified_turns(self):
        self.assertEqual(self.prompts(
            prompt("Older request", False), usage("a"),
            start("b"), prompt("Newer request"), usage("b"),
        ), ["Older request", "Newer request"])

    def test_turn_context_can_follow_the_request(self):
        self.assertEqual(self.prompts(
            prompt("First request"), row("turn_context", turn_id="a"), usage("a"),
            start("b"), prompt("Second request"), usage("b"),
        ), ["First request", "Second request"])

    def test_multimodal_modern_prompt_keeps_only_text_fragments(self):
        mixed = row("event_msg", type="item_completed", item={"type": "UserMessage", "content": [
            {"type": "image", "text": None}, {"text": "Review the graph"},
            {"type": "other", "text": 7}, {"text": " and summarize"},
        ]})
        self.assertEqual(self.prompts(start("a"), mixed, usage("a")), ["Review the graph and summarize"])

    def test_nontext_modern_prompt_does_not_hide_legacy_prompt(self):
        mixed = row("event_msg", type="item_completed", item={"type": "UserMessage", "content": [
            {"type": "image"}, {"text": " \t"},
        ]})
        self.assertEqual(self.prompts(mixed, prompt("Review the graph", False), usage("a")), ["Review the graph"])

    def test_response_only_turns_keep_their_own_request(self):
        def response(*parts):
            return row("response_item", type="message", role="user", content=list(parts))

        self.assertEqual(self.prompts(
            start("a"), response({"text": "File context:\n<INSTRUCTIONS>Fixture policy"}),
            response({"type": "input_image"}), response({"text": "Review "}, {"text": "the chart"}),
            response({"text": "Duplicate response copy"}), usage("a"),
            start("b"), usage("b"), row("event_msg", type="task_complete", turn_id="b"),
            response({"text": "Unattributed text after completion"}),
            start("c"), response({"text": "Compare the results"}), usage("c"),
        ), ["Review the chart", None, "Compare the results"])

    def test_response_fallback_yields_to_either_prompt_event_in_the_same_turn(self):
        def response(text):
            return row("response_item", type="message", role="user", content=[{"text": text}])

        for modern in (False, True):
            with self.subTest(modern=modern):
                self.assertEqual(self.prompts(
                    start("a"), response("First copy"), prompt("First event", modern), usage("a"),
                    start("b"), prompt("Second event", modern), response("Second copy"), usage("b"),
                    start("c"), response("Only a response copy"), usage("c"),
                ), ["First event", "Second event", "Only a response copy"])
