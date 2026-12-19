"""Use iteration counts, not timing thresholds, to guard turn aggregation."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tracemalloc
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"

sys.path.insert(0, str(SCRIPTS))
try:
    import extract
finally:
    sys.path.pop(0)


class CountedSteps(list):
    visits = 0

    def __iter__(self):
        for item in super().__iter__():
            self.visits += 1
            yield item


def transcript(turns):
    rows = []
    for turn in range(turns):
        start = 3 * turn
        for offset in [0, 1, 2]:
            stamp = f"2026-01-01T{start // 3600:02}:{start // 60 % 60:02}:{start % 60 + offset:02}Z"
            if offset == 0:
                rows.append({"timestamp": stamp, "type": "user",
                             "message": {"content": f"Question {turn + 1}"}})
            else:
                rows.append({"timestamp": stamp, "type": "assistant",
                             "message": {"id": f"m{turn}-{offset}", "model": "fixture",
                                         "content": [{"type": "text", "text": f"Answer {turn + 1}.{offset}"}],
                                         "usage": {"input_tokens": 5, "output_tokens": 2},
                                         "stop_reason": "end_turn" if offset == 2 else None}})
    return rows


class TurnAggregation(unittest.TestCase):
    def test_finish_does_not_rescan_per_turn(self):
        turns = 160
        parsed = extract.parse_claude(transcript(turns), extract.Redactor("/repo", "/fictional/home"))
        steps = CountedSteps(parsed["steps"])
        parsed["steps"] = steps
        run = extract.finish(parsed)
        report = run["derived"]
        self.assertEqual(report["active_s"], 2 * turns)
        self.assertEqual(report["tokens"]["input"], 10 * turns)
        self.assertEqual(len(report["turns"]), turns)
        for i, row in enumerate(report["turns"]):
            self.assertEqual((row["first_step"], row["last_step"]), (2 * i + 1, 2 * i + 2))
            self.assertEqual(row["prompt"], f"Question {i + 1}")
            self.assertEqual(row["gap_before_s"], 2 if i else None)
        # Allow the existing passes for totals, edit counts, pricing and cache events.
        self.assertLessEqual(steps.visits, 36 * len(steps))


class CountedTurnId(str):
    comparisons = 0
    __hash__ = str.__hash__

    def __eq__(self, other):
        type(self).comparisons += 1
        return super().__eq__(other)


class CodexTurnNumbering(unittest.TestCase):
    def test_parse_indexes_first_seen_turns_without_rescanning(self):
        distinct = 256
        stamp = "2026-01-01T00:00:00Z"
        ids = ([CountedTurnId(f"id-{n}") for n in range(distinct)] + [None]
               + [CountedTurnId(f"id-{n}") for n in reversed(range(distinct))]
               + [None])
        rows = [{"type": "session_meta", "timestamp": stamp, "payload": {}}]
        rows += [{"type": "token_usage_record", "timestamp": stamp,
                  "payload": {"turn_id": turn_id, "usage": {
                      "input_tokens": 3, "cached_input_tokens": 0,
                      "output_tokens": 1, "reasoning_output_tokens": 0,
                  }}} for turn_id in ids]
        CountedTurnId.comparisons = 0
        parsed = extract.parse_codex(rows, extract.Redactor("/repo", "/fictional/home"))
        expected = (list(range(1, distinct + 2)) + list(range(distinct, 0, -1))
                    + [distinct + 1])
        self.assertEqual([step["turn"] for step in parsed["steps"]], expected)
        self.assertLessEqual(CountedTurnId.comparisons, 8 * len(ids))


    def test_each_call_uses_its_declared_turn_window(self):
        stamp = "2026-01-01T00:00:00Z"

        def start(turn, **fields):
            return {"type": "event_msg", "timestamp": stamp,
                    "payload": {"type": "task_started", "turn_id": turn, **fields}}

        def call(turn, tokens):
            return {"type": "token_usage_record", "timestamp": stamp,
                    "payload": {"turn_id": turn, "usage": {
                        "input_tokens": tokens, "cached_input_tokens": 0,
                        "output_tokens": 0, "reasoning_output_tokens": 0,
                    }}}

        meta = {"type": "session_meta", "timestamp": stamp, "payload": {}}
        redactor = extract.Redactor("/repo", "/fictional/home")
        rows = [meta, start("a", model_context_window=1000), call("a", 800),
                start("b", model_context_window=4000), call("b", 1000),
                call("a", 700), start("c"), call("c", 600)]
        run = extract.finish(extract.parse_codex(rows, redactor))
        self.assertEqual([s["window_pct"] for s in run["steps"]], [80.0, 25.0, 70.0, 15.0])
        self.assertEqual(run["derived"]["max_window_pct"], 80.0)
        self.assertEqual(run["derived"]["max_input"], 1000)
        self.assertTrue(all("_context_window" not in s for s in run["steps"]))

        rows = [meta, start("a"), call("a", 5),
                start("b", model_context_window=1000), call("b", 0)]
        run = extract.finish(extract.parse_codex(rows, redactor))
        self.assertEqual([s["window_pct"] for s in run["steps"]], [None, 0.0])
        self.assertEqual(run["derived"]["max_window_pct"], 0.0)


class ClaudeTimestampAggregation(unittest.TestCase):
    def test_avoids_materializing_a_second_list_of_timestamps(self):
        stamp = "2026-01-01T00:00:00Z"
        last = "2026-01-01T00:01:00Z"
        rows = [{"type": "system", "timestamp": last}] + [
            {"type": "system", "timestamp": stamp}
        ] * 20_000 + [{"type": "system"}]
        redactor = extract.Redactor("/repo", "/fictional/home")
        tracemalloc.start()
        try:
            parsed = extract.parse_claude(rows, redactor)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(parsed["t0"], extract.ts(stamp))
        self.assertEqual(parsed["end"], extract.ts(last))
        self.assertEqual(parsed["last_ts"], extract.ts(last))
        # Existing filtering still copies row references; no retained floats per row.
        self.assertLess(peak, 3 * len(rows) * 8)

    def test_untimed_and_timed_step_controls(self):
        redactor = extract.Redactor("/repo", "/fictional/home")
        empty = extract.parse_claude([{"type": "system"}], redactor)
        self.assertEqual((empty["t0"], empty["end"], empty["last_ts"]), (0, None, None))
        rows = transcript(2)
        rows.insert(0, {"type": "system", "timestamp": "2025-12-31T23:59:00Z"})
        parsed = extract.parse_claude(rows, redactor)
        self.assertEqual(parsed["t0"], extract.ts(rows[1]["timestamp"]))
        self.assertEqual(parsed["active_s"], 4)
        self.assertEqual(parsed["end"], extract.ts(rows[-1]["timestamp"]))


if __name__ == "__main__":
    unittest.main()
