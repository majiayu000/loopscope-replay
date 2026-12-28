"""Cumulative Codex snapshots do not establish calls for step-by-step replays."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_pipeline import SCRIPTS


def event(kind, **fields):
    return {"type": "event_msg", "payload": {"type": kind, **fields}}


def snapshot(**counts):
    return event("token_count", info={"total_token_usage": counts, "last_token_usage": counts},
                 rate_limits=None)


class CodexUsageSnapshots(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.env = {**os.environ, "HOME": tmp.name, "CODEX_HOME": str(self.home / "profile")}
        self.log = self.home / "profile/sessions/2026/01/01/rollout-demo.jsonl"
        self.log.parent.mkdir(parents=True)
        self.report = self.home / "run.json"

    def write(self, rows):
        rows = [{"type": "session_meta", "payload": {"cwd": "/fixture"}},
                event("user_message", message="Check the example"), *rows]
        self.log.write_text("".join(json.dumps({**row, "timestamp": "2026-01-01T00:00:00Z"}) + "\n"
                                    for row in rows), encoding="utf-8")

    def invoke(self, script, *args):
        return subprocess.run([sys.executable, SCRIPTS / script, *args], capture_output=True,
                              env=self.env, text=True)

    def listing(self, *args):
        result = self.invoke("sessions.py", "--agent", "codex", *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def extract(self):
        return self.invoke("extract.py", self.log, "--no-git-identity", "-o", self.report)

    def test_repeated_snapshots_cannot_replace_an_existing_replay_with_zero_calls(self):
        counts = {"input_tokens": 4000, "cached_input_tokens": 2000, "output_tokens": 300,
                  "reasoning_output_tokens": 25, "total_tokens": 4300}
        answer = {"type": "response_item", "payload": {"type": "message", "role": "assistant",
                  "content": [{"type": "output_text", "text": "Checked the example."}]}}
        self.write([answer, snapshot(**counts), event("token_count", info=None), snapshot(**counts)])
        self.report.write_bytes(b"previously verified output")
        result = self.extract()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("token_count", result.stderr)
        self.assertIn("token_usage_record", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.report.read_bytes(), b"previously verified output")

    def test_observed_activity_without_any_measured_call_preserves_existing_report(self):
        reply = {"type": "response_item", "payload": {"type": "message", "role": "assistant",
                 "content": [{"type": "output_text", "text": "Checked the example."}]}}
        tool = {"type": "response_item", "payload": {"type": "function_call",
                "name": "exec_command", "call_id": "fixture"}}
        failed = event("item_completed", item={"type": "CommandExecution", "id": "fixture",
                       "command": ["pytest"], "exit_code": 1})
        thought = {"type": "response_item", "payload": {"type": "reasoning"}}
        for records in ([reply], [tool, failed], [thought]):
            with self.subTest(records=records):
                self.write([event("task_started", turn_id="a"), *records,
                            event("turn_aborted", turn_id="a")])
                self.report.write_bytes(b"previously verified output")
                result = self.extract()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("response activity", result.stderr)
                self.assertIn("token_usage_record", result.stderr)
                self.assertEqual(self.report.read_bytes(), b"previously verified output")

    def test_unmeasured_blank_reply_is_not_evidence_of_a_call(self):
        blank = {"type": "response_item", "payload": {"type": "message", "role": "assistant",
                 "content": [{"type": "output_text", "text": "  "}]}}
        self.write([event("task_started", turn_id="a"), blank, event("turn_aborted", turn_id="a")])
        result = self.extract()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.report.read_bytes())["derived"]["steps"], 0)

    def test_picker_keeps_snapshot_only_sessions_visible_with_unknown_calls(self):
        # A persisted estimate may carry only a total; the picker can also see JSON escapes.
        self.write([snapshot(total_tokens=4300)])
        self.log.write_text(self.log.read_text().replace('"token_count"', r'"token_coun\u0074"'))
        rows = json.loads(self.listing("--json"))
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["calls"])
        self.assertIn("calls unknown", self.listing())

    def test_exact_usage_wins_regardless_of_snapshot_order(self):
        counts = {"input_tokens": 4000, "cached_input_tokens": 2000, "output_tokens": 300,
                  "reasoning_output_tokens": 25, "total_tokens": 4300}
        exact = {"type": "token_usage_record", "payload": {"usage": counts}}
        for rows in ([snapshot(**counts), exact], [exact, snapshot(**counts)]):
            with self.subTest(first=rows[0]["type"]):
                self.write(rows)
                self.assertEqual(json.loads(self.listing("--json"))[0]["calls"], 1)
                result = self.extract()
                self.assertEqual(result.returncode, 0, result.stderr)
                data = json.loads(self.report.read_bytes())
                self.assertEqual((data["derived"]["steps"], data["derived"]["tokens"]["input"]), (1, 4000))

    def test_metadata_and_rate_limits_are_not_positive_usage(self):
        self.write([event("token_count", info=None, rate_limits={"used_percent": 90}),
                    event("token_count", info={"model_context_window": 10000}),
                    snapshot(total_tokens=0), snapshot(total_tokens=True),
                    {"type": "other", "payload": snapshot(input_tokens=4000)["payload"]}])
        self.assertEqual(json.loads(self.listing("--json"))[0]["calls"], 0)
        result = self.extract()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.report.read_bytes())["derived"]["steps"], 0)
