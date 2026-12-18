"""Use iteration counts, not timing thresholds, to guard turn aggregation."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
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


if __name__ == "__main__":
    unittest.main()
