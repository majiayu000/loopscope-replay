"""A content-only fragment cannot erase an identified Claude call's stop reason."""
import sys
import unittest

from test_claude_fragment_duration import answer, request
from test_pipeline import SCRIPTS

sys.path.insert(0, str(SCRIPTS))
try:
    import extract
    import sessions
finally:
    sys.path.pop(0)


class ClaudeStopReason(unittest.TestCase):
    def test_only_an_identified_response_can_retain_its_own_stop_reason(self):
        for owner in ("id", "requestId", "uuid", None):
            def fragment(second, **fields):
                row = answer(second, "call" if owner == "id" else None, "Fixture", 2, **fields)
                if owner in ("requestId", "uuid"):
                    row[owner] = "call"
                return row

            for missing in ({}, {"stop_reason": None}):
                with self.subTest(owner=owner, missing=missing):
                    rows = [request(0, "Explain the example"), fragment(2, stop_reason="end_turn"),
                            fragment(1, **missing)]
                    self.check(rows, owner is not None)

    def test_do_not_adopt_another_response_or_ignore_an_explicit_outcome(self):
        start = request(0, "Explain the example")
        end = answer(1, "first", "First answer", 1, stop_reason="end_turn")
        later = answer(2, "first", "Later fragment", 2)
        tool = answer(3, "first", "Tool request", 2, stop_reason="tool_use")
        for suffix in ([answer(2, "second", "New call", 2)], [tool, later],
                       [request(2, "Follow up"), later],
                       [request(2, [{"type": "tool_result", "tool_use_id": "unknown", "content": "ok"}]), later]):
            with self.subTest(suffix=suffix):
                self.check([start, end, *suffix], False)

    def check(self, rows, expected):
        parsed = extract.parse_claude(rows, extract.Redactor("/repo", "/fictional/home"))
        self.assertEqual((sessions.claude_finished(rows), parsed["finished"]), (expected, expected))
