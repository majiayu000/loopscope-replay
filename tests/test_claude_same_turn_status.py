"""Delayed fragments of an earlier Claude call do not change the latest call's status."""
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


class ClaudeSameTurnStatus(unittest.TestCase):
    def test_delayed_fragments_do_not_change_status_within_a_turn(self):
        for latest, delayed, finished in (("end_turn", "tool_use", True),
                                          (None, "end_turn", False)):
            with self.subTest(latest=latest, delayed=delayed):
                first = answer(1, "first", "Starting", 1)
                first["message"]["content"].append(
                    {"type": "tool_use", "id": "tool-a", "name": "Read",
                     "input": {"file_path": "fixture.txt"}})
                rows = [request(0, "Inspect the example"), first,
                        request(2, [{"type": "tool_result", "tool_use_id": "tool-a", "content": "ok"}]),
                        answer(3, "second", "Following up", 2, stop_reason=latest),
                        answer(4, "first", "Delayed fragment", 1, stop_reason=delayed)]
                parsed = extract.parse_claude(rows, extract.Redactor("/repo", "/fictional/home"))
                self.assertEqual([step["turn"] for step in parsed["steps"]], [1, 1])
                self.assertEqual((sessions.claude_finished(rows), parsed["finished"]), (finished, finished))
