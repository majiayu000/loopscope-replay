"""Codex status only needs the most recent lifecycle event."""
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"


class LastStatus(unittest.TestCase):
    def test_recent_status_requires_only_a_short_tail_suffix(self):
        spec = importlib.util.spec_from_file_location("status_sessions", SCRIPTS / "sessions.py")
        sessions = importlib.util.module_from_spec(spec)
        with patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
            spec.loader.exec_module(sessions)

        class Tail(list):
            visited = 0

            def count(self, rows):
                for row in rows:
                    self.visited += 1
                    yield row

            def __iter__(self):
                return self.count(super().__iter__())

            def __reversed__(self):
                return self.count(super().__reversed__())

        def event(kind):
            return {"type": "event_msg", "payload": {"type": kind}}

        with patch.object(sessions, "head_lines", return_value=[]):
            cases = [("task_complete", True), ("turn_aborted", True),
                     ("task_started", False), (None, False)]
            for latest, expected in cases:
                with self.subTest(latest=latest):
                    old = event("task_progress" if latest is None else "task_complete")
                    suffix = [event(latest)] if latest else []
                    tail = Tail([old] * 512 + suffix + [event("token_count")])
                    with patch.object(sessions, "tail_lines", return_value=tail):
                        self.assertEqual(sessions.codex(None)["finished"], expected)
                    self.assertEqual(tail.visited, 2 if latest else len(tail))
