"""A Claude export starting mid-turn must not move later user requests backward."""
import json
from pathlib import Path
import tempfile
import unittest

from test_claude_fragment_duration import answer, request
from test_pipeline import extract


class ClaudePartialTurns(unittest.TestCase):
    def export(self, rows):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "claude.jsonl"
            source.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            result, report, _ = extract(source, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            return report

    def test_partial_export_does_not_attach_a_later_request_to_earlier_work(self):
        report = self.export([
            answer(1, "early", "Earlier work", 5),
            answer(4, "early-next", "Earlier follow-up", 3),
            request(20, "A new request"),
            answer(24, "new", "A new answer", 7),
            request(30, "One more request"),
            answer(32, "last", "Final answer", 2, stop_reason="end_turn"),
        ])
        self.assertEqual(report["task"], "A new request")
        self.assertEqual([s["turn"] for s in report["steps"]], [1, 1, 2, 3])
        turns = report["derived"]["turns"]
        self.assertEqual([(t["prompt"], t["first_step"], t["last_step"]) for t in turns],
                         [(None, 1, 2), ("A new request", 3, 3), ("One more request", 4, 4)])
        self.assertEqual(report["derived"]["active_s"], 9.0)  # 3 + 4 + 2

    def test_request_with_no_new_response_does_not_relabel_an_earlier_fragment(self):
        report = self.export([
            answer(1, "early", "Earlier work", 5),
            request(20, "An unanswered request"),
            answer(23, "early", "Delayed fragment of the earlier response", 10),
        ])
        self.assertEqual(report["task"], "An unanswered request")
        self.assertEqual([(t["turn"], t["prompt"]) for t in report["derived"]["turns"]],
                         [(1, None)])
        self.assertEqual(len(report["steps"]), 1)
        self.assertIsNone(report["derived"]["active_s"])
