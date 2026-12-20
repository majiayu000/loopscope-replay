"""Zero elapsed time is a measurement, not a missing observation."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_pipeline import SCRIPTS


class ZeroDuration(unittest.TestCase):
    def export(self, rows):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = root / "authored.jsonl"
            report = root / "report.json"
            session.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            subprocess.run(
                [sys.executable, SCRIPTS / "extract.py", session, "--no-git-identity", "-o", report],
                env={**os.environ, "HOME": tmp, "TZ": "UTC0"},
                check=True, capture_output=True,
            )
            return json.loads(report.read_bytes())

    def codex(self, end=None):
        start = "2026-01-01T00:00:01Z"
        rows = [
            {"type": "session_meta", "timestamp": start, "payload": {}},
            {"type": "event_msg", "timestamp": start, "payload": {"type": "task_started"}},
        ]
        if end is not None:
            rows.append({"type": "event_msg", "timestamp": end, "payload": {"type": "task_complete"}})
        return self.export(rows)["derived"]

    def test_codex_zero_and_unmeasured_intervals_are_distinct(self):
        observed = self.codex("2026-01-01T00:00:01Z")
        self.assertEqual(observed["active_s"], 0.0)
        self.assertEqual(observed["duration_s"], 0.0)
        unfinished = self.codex()
        self.assertIsNone(unfinished["active_s"])
        self.assertIsNone(unfinished["duration_s"])

    def test_positive_codex_interval_is_unchanged(self):
        observed = self.codex("2026-01-01T00:00:03Z")
        self.assertEqual(observed["active_s"], 2.0)
        self.assertEqual(observed["duration_s"], 2.0)

    def test_codex_elapsed_time_includes_an_aborted_final_turn(self):
        rows = [
            {"type": "session_meta", "timestamp": "2026-01-01T00:00:00Z", "payload": {}},
        ]
        for second, kind in [(1, "task_started"), (3, "task_complete"),
                             (5, "task_started"), (8, "turn_aborted")]:
            rows.append({"type": "event_msg", "timestamp": f"2026-01-01T00:00:{second:02d}Z",
                         "payload": {"type": kind}})
        observed = self.export(rows)["derived"]
        self.assertEqual(observed["active_s"], 5.0)
        self.assertEqual(observed["duration_s"], 7.0)
        aborted_only = self.export([rows[0], *rows[-2:]])["derived"]
        self.assertEqual(aborted_only["active_s"], 3.0)
        self.assertEqual(aborted_only["duration_s"], 3.0)

    def test_claude_rounded_zero_keeps_the_active_measurement(self):
        report = self.export([
            {"type": "user", "timestamp": "2026-01-01T00:00:00Z",
             "message": {"content": "Check the guide"}},
            {"type": "assistant", "timestamp": "2026-01-01T00:00:00.010Z",
             "message": {"id": "demo", "stop_reason": "end_turn", "content": []}},
        ])
        self.assertEqual(report["derived"]["active_s"], 0.0)
        self.assertEqual(report["derived"]["duration_s"], 0.0)

    def test_claude_single_response_without_request_has_no_active_measurement(self):
        report = self.export([
            {"type": "assistant", "timestamp": "2026-01-01T00:00:00Z",
             "message": {"id": "demo", "stop_reason": "end_turn", "content": []}},
        ])
        self.assertIsNone(report["derived"]["active_s"])

    def test_captured_unix_epoch_is_not_a_missing_end(self):
        epoch = "1970-01-01T00:00:00Z"
        report = self.export([
            {"type": "user", "timestamp": epoch, "message": {"content": "Check the guide"}},
            {"type": "assistant", "timestamp": epoch,
             "message": {"id": "demo", "stop_reason": "end_turn", "content": []}},
        ])
        self.assertEqual(report["snapshot_at"], "1970-01-01T00:00+00:00")
        self.assertEqual(report["derived"]["duration_s"], 0.0)
