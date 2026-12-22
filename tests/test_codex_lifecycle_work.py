"""Keep Codex lifecycle metrics stable without separate whole-session scans."""
import unittest
from unittest.mock import patch

from test_pipeline import SCRIPTS
import sys

sys.path.insert(0, str(SCRIPTS))
try:
    import extract
finally:
    sys.path.pop(0)


class CountedRows(list):
    visits = 0

    def __iter__(self):
        for item in super().__iter__():
            self.visits += 1
            yield item


class CodexLifecycleWork(unittest.TestCase):
    def test_lifecycle_uses_one_summary_pass(self):
        def row(kind, stamp, event=None):
            return {"type": kind, "timestamp": f"2026-01-01T00:00:{stamp:02}Z",
                    "payload": {"type": event} if event else {}}

        # Deliberately unordered times, a terminal without a start, aborted
        # and zero-length turns, and an unmatched final start.
        rows = CountedRows([
            row("session_meta", 0), row("turn_context", 0), row("world_state", 0),
            row("event_msg", 14, "task_complete"),
            row("event_msg", 1, "task_started"),
            row("event_msg", 4, "turn_aborted"),
            row("event_msg", 5, "task_started"),
            row("event_msg", 5, "task_complete"),
        ] + [row("event_msg", 18, "other") for _ in range(1024)] +
            [row("event_msg", 6, "task_started")])
        redactor = extract.Redactor("/repo", "/fictional/home")
        with patch.object(extract, "ts", wraps=extract.ts) as stamps:
            parsed = extract.parse_codex(rows, redactor)
        self.assertEqual(parsed["end"], extract.ts("2026-01-01T00:00:14Z"))
        self.assertEqual(parsed["last_ts"], extract.ts("2026-01-01T00:00:18Z"))
        self.assertEqual(parsed["active_s"], 3.0)
        self.assertFalse(parsed["finished"])
        self.assertLessEqual(rows.visits, 2 * len(rows) + 16)
        self.assertLessEqual(stamps.call_count, len(rows) + 1)

        # Completion follows record order, not the maximum timestamp.
        rows.append(row("event_msg", 8, "turn_aborted"))
        parsed = extract.parse_codex(rows, redactor)
        self.assertEqual(parsed["end"], extract.ts("2026-01-01T00:00:14Z"))
        self.assertEqual(parsed["active_s"], 5.0)
        self.assertTrue(parsed["finished"])
