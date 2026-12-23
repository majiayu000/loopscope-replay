"""The work duration includes the final recorded fragment of a Claude response."""
import json
from pathlib import Path
import tempfile
import unittest

from test_pipeline import extract


def row(second, kind, **fields):
    return {"type": kind, "timestamp": f"2026-01-01T00:{second // 60:02}:{second % 60:02}Z", **fields}


def request(second, content):
    return row(second, "user", message={"content": content})


def answer(second, identity, content, tokens, **fields):
    return row(second, "assistant", message={
        "id": identity, "model": "claude-sonnet-4-5",
        "content": [{"type": "text", "text": content}],
        "usage": {"input_tokens": 100, "output_tokens": tokens},
        **fields,
    })


class ClaudeFragmentDuration(unittest.TestCase):
    def export(self, rows):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "claude.jsonl"
            path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            result, report, _ = extract(path, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            return report

    def test_final_fragment_counts_towards_active_work_not_an_extra_call(self):
        rows = [
            request(0, "Explain the parser"),
            answer(1, "first", "Starting the explanation", 5),
            answer(40, "first", "The completed explanation", 70, stop_reason="end_turn"),
            row(45, "system", subtype="turn_duration"),
            row(55, "assistant", isApiErrorMessage=True, message={
                "id": "synthetic-error", "model": "<synthetic>", "content": []}),
            request(60, "Show a shorter version"),
            answer(63, "second", "A short explanation", 20, stop_reason="end_turn"),
        ]
        report = self.export(rows)
        self.assertEqual(report["derived"]["active_s"], 43.0)
        self.assertEqual(report["derived"]["duration_s"], 63.0)
        self.assertEqual([(s["t"], s["output"]) for s in report["steps"]], [(1.0, 70), (63.0, 20)])
        self.assertEqual(report["derived"]["steps"], 2)

        # Replays differ only in the measured active duration, not in
        # call count, usage, cost, timeline positions, or subsequent gap.
        control = list(rows)
        control[2] = {**rows[2], "timestamp": rows[1]["timestamp"]}
        reference = self.export(control)
        self.assertEqual(reference["derived"]["active_s"], 4.0)
        report["derived"]["active_s"] = 4.0
        self.assertEqual(report, reference)

    def test_late_fragments_do_not_double_count_overlapping_turns(self):
        report = self.export([
            request(0, "First request"),
            answer(1, "first", "First partial", 5),
            request(10, "Second request"),
            answer(11, "second", "Second partial", 5),
            answer(40, "first", "First final", 70, stop_reason="end_turn"),
            answer(45, "second", "Second final", 20, stop_reason="end_turn"),
        ])
        self.assertEqual(report["derived"]["active_s"], 45.0)
        self.assertEqual(report["derived"]["duration_s"], 45.0)
        self.assertEqual([(s["turn"], s["t"], s["output"]) for s in report["steps"]],
                         [(1, 1.0, 70), (2, 11.0, 20)])

    def test_contained_turns_and_disjoint_turns_preserve_idle_gaps(self):
        report = self.export([
            request(0, "First request"),
            answer(1, "first", "First partial", 5),
            request(10, "Second request"),
            answer(12, "second", "Second partial", 5),
            answer(20, "second", "Second final", 20, stop_reason="end_turn"),
            answer(40, "first", "First final", 70, stop_reason="end_turn"),
            request(60, "Third request"),
            answer(65, "third", "Third final", 20, stop_reason="end_turn"),
        ])
        self.assertEqual(report["derived"]["active_s"], 45.0)
        self.assertEqual(report["derived"]["duration_s"], 65.0)
        self.assertEqual(report["derived"]["steps"], 3)

    def test_equal_timestamp_fragments_and_idle_system_records_do_not_add_time(self):
        report = self.export([
            request(0, "Explain the parser"),
            answer(4, "first", "Start", 5),
            answer(4, "first", "End", 10, stop_reason="end_turn"),
            row(30, "system", subtype="turn_duration"),
        ])
        self.assertEqual(report["derived"]["active_s"], 4.0)
        self.assertEqual(report["derived"]["steps"], 1)

    def test_lone_response_without_request_still_has_no_measured_interval(self):
        report = self.export([
            answer(1, "first", "Start", 5),
            answer(6, "first", "End", 10, stop_reason="end_turn"),
        ])
        self.assertIsNone(report["derived"]["active_s"])
        self.assertEqual(report["derived"]["steps"], 1)
