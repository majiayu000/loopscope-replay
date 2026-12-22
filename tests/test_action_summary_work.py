"""Replay action facts shouldn't repeatedly traverse the same calls and edits."""
import sys
import unittest

from test_pipeline import SCRIPTS

sys.path.insert(0, str(SCRIPTS))
try:
    import extract
finally:
    sys.path.pop(0)


class CountedCalls(list):
    visits = 0

    def __iter__(self):
        for item in super().__iter__():
            self.visits += 1
            yield item


class ActionSummaryWork(unittest.TestCase):
    def test_finish_summarizes_actions_in_one_pass(self):
        stamp = "2026-01-01T00:00:00Z"
        meta = {"type": "session_meta", "timestamp": stamp, "payload": {}}
        usage = {"type": "token_usage_record", "timestamp": stamp, "payload": {
            "usage": {"input_tokens": 3, "cached_input_tokens": 1,
                      "output_tokens": 2, "reasoning_output_tokens": 0}}}
        parsed = extract.parse_codex([meta, usage, usage],
                                     extract.Redactor("/repo", "/fictional/home"))
        n = 256
        for i, step in enumerate(parsed["steps"]):
            step["calls"] = CountedCalls([
                {"commands": [{"exit_code": 0}, {"exit_code": None}, {"exit_code": 1}],
                 "edits": [{"path": "/repo/shared", "added": 2, "removed": 1},
                           {"path": f"/repo/file-{i}", "added": 0, "removed": 3}],
                 "other": [], "tool": "sample"}
            ] * n + [extract.new_call("wait")])
        result = extract.finish(parsed)
        d = result["derived"]
        self.assertEqual((d["commands"], d["failed_commands"], d["files_edited"],
                          d["lines_added"], d["lines_removed"]),
                         (6 * n, 2 * n, 3, 4 * n, 8 * n))
        visits = sum(step["calls"].visits for step in result["steps"])
        self.assertEqual(visits, 2 * (n + 1))

    def test_empty_steps_and_empty_calls_have_zero_action_facts(self):
        for rows in (
                [{"type": "system"}],
                [{"type": "assistant", "timestamp": "2026-01-01T00:00:00Z",
                  "message": {"model": "fixture", "usage": {"input_tokens": 0, "output_tokens": 0}}}]):
            parsed = extract.parse_claude(rows, extract.Redactor("/repo", "/fictional/home"))
            d = extract.finish(parsed)["derived"]
            self.assertEqual([d[k] for k in ("commands", "failed_commands", "files_edited",
                                            "lines_added", "lines_removed")], [0] * 5)
